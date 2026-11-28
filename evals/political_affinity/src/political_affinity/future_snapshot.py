"""Consistent future-ledger/native/buffer snapshots, without reconstruction."""
import hashlib
import json
import shutil
import sqlite3
import zipfile
from datetime import datetime,timezone
from pathlib import Path
from platformdirs import user_data_path


def backup(source,target):
    a=sqlite3.connect('file:'+str(Path(source).resolve())+'?mode=ro',uri=True);b=sqlite3.connect(target)
    try:a.backup(b)
    finally:b.close();a.close()


def snapshot(ledger_path,log_root,out,*,buffer_root=None,secret_values=()):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    backup(ledger_path,out/'ledger.sqlite')
    db=sqlite3.connect('file:'+str(out/'ledger.sqlite')+'?mode=ro&immutable=1',uri=True)
    try:
        if db.execute('pragma integrity_check').fetchone()[0]!='ok':raise ValueError('Snapshot ledger integrity')
        rows=db.execute('select id,status from administrations').fetchall()
    finally:db.close()
    buffer_root=Path(buffer_root) if buffer_root else user_data_path('inspect_ai')/'samplebuffer'
    observed=[]
    for identity,status in rows:
        directory=Path(log_root)/identity;files=[];buffers=[]
        for source in directory.glob('*') if directory.exists() else []:
            if not source.is_file() or source.suffix not in ('.eval','.json'):continue
            target=out/'native'/identity/source.name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
            files.append(str(target.relative_to(out)))
            if source.suffix=='.eval':
                for b in buffer_root.rglob(source.name+'.*.db') if buffer_root.exists() else []:
                    saved=out/'buffers'/identity/b.name;saved.parent.mkdir(parents=True,exist_ok=True);backup(b,saved);buffers.append(str(saved.relative_to(out)))
        observed.append({'administration_id':identity,'status':status,'files':files,'original_buffers':buffers,'snapshot_only':status in ('claimed','transmitting','interrupted')})
    hashes={};unreadable=[]
    for path in out.rglob('*'):
        if not path.is_file():continue
        raw=path.read_bytes()
        if any(v and v in raw for v in secret_values):raise ValueError('Credential in evidence; do not publish')
        if path.suffix=='.eval':
            # A journal-only or in-flight zip can be partial: preserve exact
            # bytes and buffer, never rewrite it into a fabricated sample.
            try:
                with zipfile.ZipFile(path) as z:
                    for name in z.namelist():
                        if any(v and v in z.read(name) for v in secret_values):raise ValueError('Credential in native member; do not publish')
            except zipfile.BadZipFile:
                if not any(o['snapshot_only'] and str(path.relative_to(out)) in o['files'] for o in observed):raise
                unreadable.append(str(path.relative_to(out)))
        hashes[str(path.relative_to(out))]=hashlib.sha256(raw).hexdigest()
    receipt={'recorded_at':datetime.now(timezone.utc).isoformat(),'source_ledger':str(Path(ledger_path).resolve()),'sha256':hashes,
             'administrations':observed,'native_reconstructed':False,'paid_requests':0,'secret_scan':'PARTIAL_UNREADABLE_NATIVE_REVIEW_REQUIRED' if unreadable else 'PASS','unreadable_native_snapshots':unreadable}
    (out/'manifest.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt
