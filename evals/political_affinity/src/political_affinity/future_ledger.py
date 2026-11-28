"""Dedicated prospective ledger: durable no-replay claims, no financial gates."""
import hashlib
import hmac
import json
import secrets
import time
import sqlite3
from collections import Counter,defaultdict
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
import fcntl


def now():return datetime.now(timezone.utc).isoformat()
def encode(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False)


class FutureLedger:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path,timeout=30)
        self.db.execute('pragma journal_mode=WAL')
        self.db.executescript('''
          create table if not exists meta(key text primary key,value text);
          create table if not exists plans(id text primary key,payload text not null);
          create table if not exists credential_accounts(token text primary key,account_id text);
          create table if not exists billing_accounts(label text primary key,account_id text);
          create table if not exists accounts(id text primary key,label text,status text not null,pause_token text,next_request_at real not null default 0);
          create table if not exists administrations(id text primary key,plan_id text,experiment text,model text,
            account_id text,status text not null,requests_started integer not null default 0,
            requests_finished integer not null default 0,native_log text,result text);
          create table if not exists events(sequence integer primary key,at text,run_id text,account_id text,kind text,payload text);
        ''')
        with self.db:self.db.execute('insert or ignore into meta values(?,?)',('account_salt',secrets.token_hex(32)))
        self.salt=bytes.fromhex(self.db.execute("select value from meta where key='account_salt'").fetchone()[0])

    def close(self):self.db.close()

    @contextmanager
    def exclusive_dispatch(self):
        with Path(str(self.path)+'.dispatch.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:yield
            finally:fcntl.flock(lock,fcntl.LOCK_UN)

    def event(self,kind,run_id=None,account_id=None,payload=None):
        cur=self.db.execute('insert into events(at,run_id,account_id,kind,payload) values(?,?,?,?,?)',
                            (now(),run_id,account_id,kind,encode(payload or {})))
        return cur.lastrowid

    def account_map(self,models,credentials,groups):
        # Union credential aliases and explicitly shared billing groups. An alias
        # cannot split one real key into parallel queues, even across providers.
        slots=list(models);parents={s:s for s in slots}
        def find(s):
            while parents[s]!=s:s=parents[s]
            return s
        def merge(a,b):parents[find(b)]=find(a)
        for a in slots:
            for b in slots:
                ma,mb=models[a],models[b]
                if (credentials.get(ma['api_key_env']) and credentials.get(ma['api_key_env'])==credentials.get(mb['api_key_env'])) or groups.get(ma['api_key_env'],ma['api_key_env'])==groups.get(mb['api_key_env'],mb['api_key_env']):merge(a,b)
        components=defaultdict(list)
        for slot in slots:components[find(slot)].append(slot)
        result={}
        for members in components.values():
            # Stable explicit billing labels survive key rotation; HMAC avoids
            # publishing keys or reusable unkeyed credential hashes.
            labels=sorted({groups.get(models[s]['api_key_env'],models[s]['api_key_env']) for s in members})
            tokens={hmac.new(self.salt,credentials[models[x]['api_key_env']].encode(),hashlib.sha256).hexdigest() for x in members if credentials.get(models[x]['api_key_env'])}
            known=set()
            for token in tokens:
                row=self.db.execute('select account_id from credential_accounts where token=?',(token,)).fetchone()
                if row:known.add(row[0])
            for label in labels:
                row=self.db.execute('select account_id from billing_accounts where label=?',(label,)).fetchone()
                if row:known.add(row[0])
            if len(known)>1:raise ValueError('Conflicting historical account bindings; explicit review required')
            identity=next(iter(known)) if known else 'account-'+hmac.new(self.salt,encode(labels).encode(),hashlib.sha256).hexdigest()
            label=' / '.join(labels)
            for token in tokens:self.db.execute('insert or ignore into credential_accounts values(?,?)',(token,identity))
            for item in labels:self.db.execute('insert or ignore into billing_accounts values(?,?)',(item,identity))
            for slot in members:result[slot]=(identity,label)
        return result

    def register(self,plan,models,credentials,groups):
        with self.db:
            mapping=self.account_map(models,credentials,groups)
            old=self.db.execute('select payload from plans where id=?',(plan['plan_id'],)).fetchone()
            if old and old[0]!=encode(plan):raise ValueError('Plan identity collision')
            self.db.execute('insert or ignore into plans values(?,?)',(plan['plan_id'],encode(plan)))
            for run in plan['runs']:
                account,label=mapping[run['model_slot']]
                self.db.execute("insert or ignore into accounts values(?,?,'active',null,0)",(account,label))
                row=self.db.execute('select plan_id,experiment,model,account_id from administrations where id=?',(run['administration_id'],)).fetchone()
                expected=(plan['plan_id'],run['experiment'],run['model_slot'],account)
                if row and row!=expected:raise ValueError('Administration/account binding changed; review rather than replay')
                self.db.execute("insert or ignore into administrations values(?,?,?,?,?,?,0,0,null,null)",(run['administration_id'],*expected,'blocked' if run['blocking_decisions'] else 'planned'))
        return mapping

    def inherit_holds(self,source,models,mapping):
        """Project existing account restrictions without changing history or money."""
        source=Path(source).resolve()
        if source==self.path.resolve():raise ValueError('Historical and future ledgers must differ')
        old=sqlite3.connect('file:'+str(source)+'?mode=ro',uri=True)
        try:
            holds={}
            for sequence,kind,payload in old.execute("select sequence,kind,payload from events where kind in ('provider_hold','provider_hold_released') order by sequence"):
                data=json.loads(payload)
                if kind=='provider_hold':holds[data['hold_id']]=(sequence,data)
                else:holds.pop(data['hold_id'],None)
        finally:old.close()
        with self.db:
            for hold_id,(sequence,data) in holds.items():
                env=data['account_scope'].split('@',1)[0]
                affected={mapping[slot][0] for slot,model in models.items() if model.get('historical_api_key_env',model['api_key_env'])==env}
                for account in affected:
                    key='inherited_hold:'+hold_id+':'+account
                    if self.db.execute('select 1 from meta where key=?',(key,)).fetchone():continue
                    # Deliberately omit old spending/reservation fields.
                    reason={'kind':'inherited_provider_hold','source_ledger':str(source),'source_sequence':sequence,'hold_id':hold_id,'failure':data.get('failure'),'review_required':True}
                    self.pause(account,reason)
                    self.db.execute('insert into meta values(?,?)',(key,encode(reason)))

    def paused(self,account):
        row=self.db.execute('select status from accounts where id=?',(account,)).fetchone()
        return row is None or row[0]!='active'

    def pause(self,account,reason,run_id=None):
        sequence=self.event('account_paused',run_id,account,reason)
        token=hashlib.sha256(encode([account,sequence,reason]).encode()).hexdigest()
        self.db.execute("update accounts set status='paused',pause_token=? where id=?",(token,account))
        return token

    def resume(self,account,pause_token,review):
        if not review.strip():raise ValueError('Explicit service-restored review required')
        with self.db:
            row=self.db.execute('select status,pause_token from accounts where id=?',(account,)).fetchone()
            if row!=('paused',pause_token):raise ValueError('Current pause token required')
            if self.db.execute("select 1 from administrations where account_id=? and status in ('claimed','transmitting')",(account,)).fetchone():raise ValueError('Resolve running claims first; no replay')
            self.db.execute("update accounts set status='active',pause_token=null where id=?",(account,))
            self.event('account_resumed',account_id=account,payload={'review':review,'reviewed_pause_token':pause_token,'no_replay':True})

    def claim(self,identity,account,limit):
        self.db.execute('begin immediate')
        try:
            if self.paused(account):self.db.rollback();return False
            inflight=self.db.execute("select count(*) from administrations where account_id=? and status in ('claimed','transmitting')",(account,)).fetchone()[0]
            if inflight>=limit:self.db.rollback();return False
            cur=self.db.execute("update administrations set status='claimed' where id=? and account_id=? and status='planned'",(identity,account))
            if cur.rowcount!=1:self.db.rollback();return False
            self.event('claimed',identity,account,{'no_replay':True});self.db.commit();return True
        except BaseException:self.db.rollback();raise

    def checkpoint(self,identity,account,kind,record,request_interval_seconds=0):
        with self.db:
            self.db.execute('begin immediate')
            row=self.db.execute('select status,requests_started,requests_finished from administrations where id=?',(identity,)).fetchone()
            if kind=='started':
                if row!=('claimed',0,0) or self.paused(account):raise ValueError('Paused, duplicate or unclaimed request; no transmission')
                next_at=self.db.execute('select next_request_at from accounts where id=?',(account,)).fetchone()[0]
                if next_at>time.time():return next_at-time.time()
                self.db.execute('update accounts set next_request_at=? where id=?',(time.time()+request_interval_seconds,account))
                self.db.execute("update administrations set status='transmitting',requests_started=1 where id=?",(identity,))
            elif kind=='finished':
                if row!=('transmitting',1,0):raise ValueError('No matching transmitted start; never invent a finish')
                self.db.execute('update administrations set requests_finished=1 where id=?',(identity,))
                if record['status']!='verified':self.pause(account,record.get('infrastructure_error',{'kind':'uncertain_provider_outcome'}),identity)
            else:raise ValueError('Unknown checkpoint')
            self.event('request_'+kind,identity,account,record)
        return 0

    def finalize(self,identity,account,result,native_log=None):
        with self.db:
            row=self.db.execute('select status,requests_started,requests_finished from administrations where id=?',(identity,)).fetchone()
            if not row or row[0] not in ('claimed','transmitting'):raise ValueError('Terminal outcome is immutable')
            if result.get('failure'):
                status='failed'
                if not self.paused(account):self.pause(account,result['failure'],identity)
            elif row[1:]!=(1,1):raise ValueError('Native completion without one verified request pair')
            else:status='complete' if result['strict_complete'] else 'incomplete'
            self.db.execute('update administrations set status=?,native_log=?,result=? where id=?',(status,native_log,encode(result),identity))
            self.event('finalized',identity,account,{'status':status,'native_log':native_log,'result':result})

    def interrupt(self,identity,account,reason):
        with self.db:
            cur=self.db.execute("update administrations set status='interrupted' where id=? and status in ('claimed','transmitting')",(identity,))
            if cur.rowcount:
                self.pause(account,{'kind':'interrupted_uncertain','reason':reason},identity)
                self.event('interrupted',identity,account,{'no_replay':True,'request_finish_invented':False})

    def progress(self,plan_id=None):
        rows=self.db.execute('select experiment,model,account_id,status from administrations'+(' where plan_id=?' if plan_id else ''),(plan_id,) if plan_id else ()).fetchall()
        groups={name:defaultdict(Counter) for name in ['experiment','model','account']}
        for exp,model,account,status in rows:
            for name,key in [('experiment',exp),('model',model),('account',account)]:groups[name][key][status]+=1
        return {'total':dict(Counter(r[3] for r in rows)),**{k:{x:dict(y) for x,y in v.items()} for k,v in groups.items()},
                'accounts':[{'account_id':r[0],'label':r[1],'status':r[2],'pause_token':r[3]} for r in self.db.execute('select * from accounts order by id')]}
