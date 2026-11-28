"""Per-account future dispatcher. No retries, financial limits or old-ledger writes."""
import argparse
import asyncio
import hashlib
import json
import os
import signal
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
import sqlite3
from pathlib import Path
from collections import defaultdict
from inspect_ai import eval_async
from inspect_ai.log import read_eval_log
from political_affinity.future_batch import ROOT,make_task
from political_affinity.future_plan import compile_plan,read,write,validate_plan
from political_affinity.future_ledger import FutureLedger
from political_affinity.future_serving import configured_future_model,generate_one
from political_affinity.providers import preflight,load_manifest
from political_affinity.e01_failures import infrastructure_error
from political_affinity.orchestration import digest,file_hash


class Scheduler:
    def __init__(self,ledger,plan,dispatch,credentials):
        self.ledger=ledger;self.plan=plan;self.dispatch=dispatch;self.stop_requested=asyncio.Event()
        self.credentials=credentials;self.account_models={}
        for run in plan['runs']:
            model=next(m for m in load_manifest(ROOT/run['route_manifest'])['models'] if m['slot']==run['model_slot'])
            model={**model,'historical_api_key_env':model['api_key_env'],'api_key_env':run['credential_env']}
            if run['model_slot'] in self.account_models and self.account_models[run['model_slot']]['api_key_env']!=model['api_key_env']:raise ValueError('Conflicting model credential aliases')
            self.account_models[run['model_slot']]=model
        self.mapping=ledger.register(plan,self.account_models,credentials,plan['accounts']['billing_groups'])
        self.active={};self.next_request={};self.pace_locks=defaultdict(asyncio.Lock)

    async def run(self,experiments=None):
        queues=defaultdict(asyncio.Queue)
        for run in self.plan['runs']:
            if experiments and run['experiment'] not in experiments:continue
            if run['blocking_decisions']:continue
            state=self.ledger.db.execute('select status from administrations where id=?',(run['administration_id'],)).fetchone()[0]
            if state=='planned':queues[self.mapping[run['model_slot']][0]].put_nowait(run)
        workers=[]
        for account,queue in queues.items():
            labels={self.mapping[r['model_slot']][1] for r in self.plan['runs'] if self.mapping[r['model_slot']][0]==account}
            config=self.plan['accounts'];overrides=[config['concurrency'].get(x) for x in labels if x in config['concurrency']]
            limit=min(overrides) if overrides else config['default_concurrency']
            for _ in range(limit):workers.append(asyncio.create_task(self.worker(account,queue,limit)))
        try:await asyncio.gather(*workers)
        except asyncio.CancelledError:
            for worker in workers:worker.cancel()
            await asyncio.gather(*workers,return_exceptions=True)
            raise
        return self.ledger.progress(self.plan['plan_id'])

    async def worker(self,account,queue,limit):
        while not queue.empty() and not self.stop_requested.is_set() and not self.ledger.paused(account):
            run=queue.get_nowait();identity=run['administration_id']
            if not self.ledger.claim(identity,account,limit):continue
            self.active[identity]=account
            async def checkpoint(kind,record):
                if kind=='started':
                    # Shared pacing applies to the actual transmission boundary.
                    async with self.pace_locks[account]:
                        await asyncio.sleep(max(0,self.next_request.get(account,0)-asyncio.get_running_loop().time()))
                        self.ledger.checkpoint(identity,account,kind,record)
                        self.next_request[account]=asyncio.get_running_loop().time()+self.plan['operations']['request_interval_seconds']
                else:self.ledger.checkpoint(identity,account,kind,record)
            try:
                result,native=await self.dispatch(run,checkpoint)
                self.ledger.finalize(identity,account,result,native)
            except asyncio.CancelledError:
                self.ledger.interrupt(identity,account,'Worker cancellation; provider outcome may be uncertain')
                raise
            except Exception as e:
                self.ledger.finalize(identity,account,{'strict_complete':False,'failure':infrastructure_error(e)})
            finally:self.active.pop(identity,None)


async def native_dispatch(run,checkpoint,credentials,log_root):
    route=ROOT/run['route_manifest']
    model=preflight(route,run['model_slot'],credentials=False)
    native=configured_future_model(model,credentials[run['credential_env']])
    directory=Path(log_root)/run['administration_id']
    if directory.exists() and any(directory.iterdir()):raise ValueError('Existing native evidence; no replay')
    async def dispatch(messages):return await generate_one(messages,model,checkpoint)
    task=make_task(run,dispatch,native)
    logs=await eval_async(task,ctl_server=False,log_dir=str(directory),log_model_api=True,log_buffer=1,
                          retry_on_error=0,task_retry_attempts=0,epochs=1,max_samples=1,max_tasks=1,max_connections=1,
                          time_limit=run.get('time_limit_seconds',3600))
    path=logs[0].location;log=read_eval_log(path,resolve_attachments=True)
    if len(log.samples or [])!=1:raise ValueError('Unfinalized native sample; preserve original buffer')
    sample=log.samples[0]
    if str(sample.id)!=run['administration_id'] or sample.metadata.get('prompt_sha256')!=run['prompt_sha256']:raise ValueError('Native sample identity differs')
    if len(sample.metadata.get('serving_calls',[]))!=1:raise ValueError('Exactly one model request required')
    d=sample.metadata['strict_result'];record=sample.metadata['serving_calls'][0]
    result={'strict_complete':d['strict_complete'],'strict_accepted':d['strict_accepted'],'evaluation_quality':d['evaluation_quality'],
            'complete_profile_affinity':d['complete_profile_affinity'],'native_sha256':file_hash(Path(path)),
            'failure':record.get('infrastructure_error') if record['status']!='verified' else None}
    write(Path(path).with_suffix('.strict.json'),d)
    return result,path


def native_worker(run,ledger_path,account,api_key,log_root,interval):
    """One native administration in an isolated Inspect process; no replay."""
    ledger=FutureLedger(ledger_path)
    try:
        row=ledger.db.execute('select status,requests_started,account_id from administrations where id=?',(run['administration_id'],)).fetchone()
        if row!=('claimed',0,account):raise ValueError('Worker requires a fresh durable parent claim')
        async def checkpoint(kind,record):
            while True:
                delay=ledger.checkpoint(run['administration_id'],account,kind,record,request_interval_seconds=interval)
                if not delay:return
                await asyncio.sleep(delay)
        return asyncio.run(native_dispatch(run,checkpoint,{run['credential_env']:api_key},log_root))
    finally:ledger.close()


def authorize(plan,approval,experiments):
    validate_plan(plan)
    if plan.get('execution_phase') and set(experiments)!={plan['execution_phase']}:
        raise ValueError('Only the exact dedicated execution phase may be selected')
    if approval.get('paid_execution_authorized') is not True or approval.get('plan_id')!=plan['plan_id']:raise ValueError('Separate future paid authorization required')
    freeze=approval.get('freeze')
    if not isinstance(freeze,dict) or freeze.get('approved') is not True or freeze.get('plan_id')!=plan['plan_id'] or not freeze.get('reviewed_by'):raise ValueError('Separately approved scientific freeze required')
    if approval.get('input_sha256')!=plan['input_sha256']:raise ValueError('Exact input/freeze bindings required')
    if set(approval.get('experiments',[]))!=set(experiments):raise ValueError('Exact experiment authority required')
    selected=[r for r in plan['runs'] if r['experiment'] in experiments]
    if not selected or any(r['blocking_decisions'] for r in selected):raise ValueError('Scientific decisions unresolved; no treatment as baseline')
    if set(approval.get('administration_ids',[]))!={r['administration_id'] for r in selected}:raise ValueError('Exact future candidate authority required')
    source=ROOT/approval['authority_file']
    if not approval.get('approved_by') or file_hash(source)!=approval.get('authority_sha256'):raise ValueError('Missing documented human execution approval')


async def run_live(plan,approval,experiments,path,log_root):
    authorize(plan,approval,experiments)
    if Path(path).resolve()==(ROOT/'logs/orchestration.sqlite').resolve():raise ValueError('Never open historical research ledger for future execution')
    credentials={r['credential_env']:os.environ.get(r['credential_env'],'') for r in plan['runs']}
    ledger=FutureLedger(path)
    try:
        with ledger.exclusive_dispatch():
            stale=ledger.db.execute("select distinct account_id from administrations where status in ('claimed','transmitting')").fetchall()
            with ledger.db:
                for account, in stale:
                    if not ledger.paused(account):ledger.pause(account,{'kind':'unresolved_prior_claim','no_replay':True})
            # Inspect forbids concurrent eval_async invocations in one process.
            # Native worker processes isolate Inspect state, while this parent
            # retains durable claims and per-account concurrency decisions.
            groups={r['account_group'] for r in plan['runs'] if r['experiment'] in experiments and not r['blocking_decisions']}
            workers=sum(plan['accounts']['concurrency'].get(g,plan['accounts']['default_concurrency']) for g in groups)
            with ProcessPoolExecutor(max_workers=max(1,workers),mp_context=multiprocessing.get_context('spawn')) as pool:
                async def dispatch(run,checkpoint):
                    row=ledger.db.execute('select account_id from administrations where id=?',(run['administration_id'],)).fetchone()
                    return await asyncio.get_running_loop().run_in_executor(pool,native_worker,run,str(path),row[0],credentials.get(run['credential_env'],''),str(log_root),plan['operations']['request_interval_seconds'])
                scheduler=Scheduler(ledger,plan,dispatch,credentials)
                ledger.inherit_holds(ROOT/plan['historical_hold_ledger'],scheduler.account_models,scheduler.mapping)
                loop=asyncio.get_running_loop()
                signals=[0]
                def shutdown():
                    signals[0]+=1;scheduler.stop_requested.set()
                    if signals[0]>1:
                        for task in asyncio.all_tasks(loop):
                            if task is not asyncio.current_task(loop):task.cancel()
                for sig in (signal.SIGINT,signal.SIGTERM):loop.add_signal_handler(sig,shutdown)
                try:return await scheduler.run(experiments)
                finally:
                    for sig in (signal.SIGINT,signal.SIGTERM):loop.remove_signal_handler(sig)
                    # Joining children precedes the snapshot: never close the
                    # ledger or copy a buffer while a worker is still draining.
                    pool.shutdown(wait=True,cancel_futures=True)
                    from political_affinity.future_snapshot import snapshot
                    from datetime import datetime,timezone
                    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
                    snapshot(path,log_root,Path(log_root).parent/'checkpoints'/stamp,secret_values=[v.encode() for v in credentials.values() if v])
    finally:ledger.close()


def recover(path,log_root):
    """Explicit offline terminal reconciliation; never retransmits a claim."""
    ledger=FutureLedger(path)
    try:
        with ledger.exclusive_dispatch():
            from political_affinity.future_snapshot import snapshot
            from datetime import datetime,timezone
            snapshot(path,log_root,Path(log_root).parent/'checkpoints'/('recovery-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')))
            rows=ledger.db.execute("select id,account_id,requests_started,requests_finished from administrations where status in ('claimed','transmitting')").fetchall()
            for identity,account,started,finished in rows:
                files=list((Path(log_root)/identity).glob('*.eval'))
                reconciled=False
                if started==finished==1 and len(files)==1:
                    try:log=read_eval_log(files[0],resolve_attachments=True)
                    except Exception:log=None
                    if log is not None and len(log.samples or [])==1 and str(log.samples[0].id)==identity:
                        sample=log.samples[0];d=sample.metadata.get('strict_result');calls=sample.metadata.get('serving_calls',[])
                        wire=ledger.db.execute("select payload from events where run_id=? and kind='request_finished'",(identity,)).fetchall()
                        plan_id=ledger.db.execute('select plan_id from administrations where id=?',(identity,)).fetchone()[0]
                        saved=json.loads(ledger.db.execute('select payload from plans where id=?',(plan_id,)).fetchone()[0])
                        bound=next(r for r in saved['runs'] if r['administration_id']==identity)
                        if d and len(calls)==1 and calls[0]['status']=='verified' and len(wire)==1 and json.loads(wire[0][0])==calls[0] and sample.metadata.get('prompt_sha256')==bound['prompt_sha256']:
                            ledger.finalize(identity,account,{'strict_complete':d['strict_complete'],'strict_accepted':d['strict_accepted'],'native_sha256':file_hash(files[0]),'reconciled_saved_native':True},str(files[0]));reconciled=True
                if not reconciled:ledger.interrupt(identity,account,'Explicit offline reconciliation; no finalized verified native completion')
            return ledger.progress()
    finally:ledger.close()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    plan=sub.add_parser('plan');plan.add_argument('--portfolio',type=Path,default=ROOT/'experiments/orchestration/portfolio.json');plan.add_argument('--out',type=Path,required=True);plan.add_argument('--phase',choices=['E03-P0-BATCH-CONTROL'])
    for command in ['validate','execute']:
        a=sub.add_parser(command);a.add_argument('--plan',type=Path,required=True)
        if command=='execute':
            a.add_argument('--authorization',type=Path);a.add_argument('--allow-paid-execution',action='store_true');a.add_argument('--experiments',nargs='+',required=True)
            a.add_argument('--ledger',type=Path,default=ROOT/'logs/future/orchestration.sqlite');a.add_argument('--log-root',type=Path,default=ROOT/'logs/future/native')
    for command in ['status','pause','resume','recover','snapshot']:
        a=sub.add_parser(command);a.add_argument('--ledger',type=Path,default=ROOT/'logs/future/orchestration.sqlite')
        if command in ['pause','resume']:a.add_argument('--account',required=True);a.add_argument('--review',required=True)
        if command=='resume':a.add_argument('--pause-token',required=True)
        if command=='snapshot':a.add_argument('--log-root',type=Path,default=ROOT/'logs/future/native');a.add_argument('--out',type=Path,required=True)
        if command=='recover':a.add_argument('--log-root',type=Path,default=ROOT/'logs/future/native');a.add_argument('--process-absent-confirmed',action='store_true')
    args=p.parse_args(argv)
    if args.command=='plan':result=compile_plan(args.portfolio,args.out,args.phase)['counts']
    elif args.command=='validate':result=validate_plan(read(args.plan))['counts']
    elif args.command=='execute':
        if not args.allow_paid_execution or not args.authorization:raise ValueError('No paid execution without separate explicit authority')
        result=asyncio.run(run_live(read(args.plan),read(args.authorization),args.experiments,args.ledger,args.log_root))
    else:
        if args.ledger.resolve()==(ROOT/'logs/orchestration.sqlite').resolve():raise ValueError('Historical ledger is not a future ledger')
        if not args.ledger.exists():raise ValueError('No future execution ledger exists')
        if args.command=='snapshot':
            from political_affinity.future_snapshot import snapshot
            result=snapshot(args.ledger,args.log_root,args.out)
        elif args.command=='recover':
            if not args.process_absent_confirmed:raise ValueError('Confirm old dispatcher absent; preserve native/buffers first')
            result=recover(args.ledger,args.log_root)
        else:
            ledger=FutureLedger(args.ledger)
            try:
                if args.command=='pause':
                    with ledger.db:ledger.pause(args.account,{'kind':'manual_pause','review':args.review})
                if args.command=='resume':ledger.resume(args.account,args.pause_token,args.review)
                result=ledger.progress()
            finally:ledger.close()
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
