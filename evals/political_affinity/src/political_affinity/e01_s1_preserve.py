"""Read-only consistent S1 ledger/native/Inspect-buffer preservation.

Never starts a runner, changes a status, reconstructs a sample or clears a hold.
The output directory must be new. Running evidence is labelled snapshot-only.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import zipfile
import inspect_ai._util.zipfile


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def backup(source,target):
    s=sqlite3.connect('file:'+str(source)+'?mode=ro',uri=True);t=sqlite3.connect(target)
    try:s.backup(t);assert t.execute('pragma integrity_check').fetchone()[0]=='ok'
    finally:t.close();s.close()


def preserve(root,ledger_path,output,buffer_root,*,secret_values=()):
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=False)
    checkpoint=output/'ledger.sqlite';backup(ledger_path,checkpoint)
    db=sqlite3.connect('file:'+str(checkpoint)+'?mode=ro&immutable=1',uri=True)
    runs=db.execute("select id,status,reservation from runs where experiment='E01-S1' order by id").fetchall();db.close()
    rows=[]
    for identity,status,cost in runs:
        row={'administration_id':identity,'status':status,'conservative_reservation_usd':cost,'snapshot_only':status=='running','files':[],'buffers':[]}
        directory=root/'logs/e01-s1'/identity
        for source in sorted(directory.glob('*')) if directory.exists() else []:
            if not source.is_file():continue
            dest=output/'native'/identity/source.name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,dest)
            row['files'].append({'path':str(dest.relative_to(output)),'sha256':sha(dest)})
            if source.suffix!='.eval':continue
            for buffer in sorted(Path(buffer_root).rglob(source.name+'.*.db')):
                b=sqlite3.connect('file:'+str(buffer)+'?mode=ro',uri=True)
                try:matches=b.execute('select count(*) from samples where id=?',(identity,)).fetchone()[0]
                finally:b.close()
                if not matches:raise ValueError('Inspect buffer identity differs from S1 run')
                target=output/'buffers'/identity/buffer.name;target.parent.mkdir(parents=True,exist_ok=True);backup(buffer,target)
                row['buffers'].append({'path':str(target.relative_to(output)),'sha256':sha(target),'consistent_backup':True})
        rows.append(row)
    # Exact credential values are checked without ever printing them.
    for file in output.rglob('*'):
        if not file.is_file():continue
        raw=file.read_bytes()
        if any(v in raw for v in secret_values):raise ValueError('Secret detected; do not publish checkpoint')
        if file.suffix=='.eval':
            with zipfile.ZipFile(file) as z:
                for name in z.namelist():
                    if any(v in z.read(name) for v in secret_values):raise ValueError('Secret in native member; do not publish')
    manifest={'ledger_sha256':sha(checkpoint),'administrations':rows,'original_source_files_unchanged':True,'native_reconstruction':False,'model_requests':0,'secret_scan':'PASS'}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');return manifest


def main():
    from political_affinity.e01_s1 import ROOT
    from platformdirs import user_data_path
    from scripts.with_credentials import credential_environment,DEFAULT_FILE,KEYS
    import os
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();env=credential_environment(DEFAULT_FILE,os.environ)
    preserve(ROOT,ROOT/'logs/orchestration.sqlite',args.output,user_data_path('inspect_ai')/'samplebuffer',secret_values=[env[k].encode() for k in KEYS if env.get(k)])
    print('Preserved consistent ledger, exact native files and available original Inspect buffers; no generation')

if __name__=='__main__':main()
