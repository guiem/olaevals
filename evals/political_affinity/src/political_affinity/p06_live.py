"""Owner-authorized P06 execution. Frozen assignments, atomic claims, no replay."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from political_affinity.p06_design import make_plan, sha256
from political_affinity.p06_freeze import BASE
from political_affinity.providers import ServingError, preflight

_CONTEXT = ContextVar('p06_live', default=None)
REVISION = 'revision-v2'


def read(root, name):
    return json.loads((Path(root)/BASE/name).read_text())


def ledger_snapshot(root):
    with sqlite3.connect(Path(root)/'logs/orchestration.sqlite') as db:
        return {'runs': [list(r) for r in db.execute('SELECT * FROM runs ORDER BY id')],
                'events': [[r[0], hashlib.sha256(json.dumps(list(r), ensure_ascii=False).encode()).hexdigest()]
                           for r in db.execute('SELECT * FROM events ORDER BY sequence')]}


def verify_archive(root, revision):
    base = Path(root)/BASE/revision
    manifest = json.loads((base/'manifest.json').read_text())
    for name, digest in manifest['inputs'].items():
        if sha256(base/'inputs'/name)!=digest:
            raise ValueError('Archived freeze changed: '+name)
    return manifest


def verify_live(root, *, credentials=False):
    root = Path(root)
    verify_archive(root, 'revision-v1')
    frozen = verify_archive(root, REVISION)
    for name, digest in frozen['inputs'].items():
        if sha256(root/name)!=digest:
            raise ValueError('Live frozen input changed: '+name)
    plan = read(root, 'plan-v1.json')
    if plan != make_plan(root):
        raise ValueError('Frozen P06 assignments changed')
    authorization = read(root, 'authorization-v2.json')
    if (authorization['questionnaires']!=60 or authorization['maximum_generation_attempts']!=7080
            or not authorization['paid_p06_authorized'] or not authorization['e01_blocked']):
        raise ValueError('P06 authorization scope mismatch')
    historical = read(root, 'inventory-v1.json')
    for name, digest in {**historical['historical_files'], **historical['native_logs']}.items():
        if name!='logs/orchestration.sqlite' and sha256(root/name)!=digest:
            raise ValueError('Historical evidence changed: '+name)
    for name, digest in historical['source_files'].items():
        if name.startswith('src/') and sha256(root/name)!=digest:
            raise ValueError('Legacy source changed: '+name)
    marker = '## Historical E00 and E01 work (preserve records below)'
    original = subprocess.check_output(['git','show',historical['head']+':evals/political_affinity/prompts/05-e00-e01-pilot-baseline.md'],cwd=root).decode()
    if original.split(marker,1)[1]!=(root/'prompts/05-e00-e01-pilot-baseline.md').read_text().split(marker,1)[1]:
        raise ValueError('Historical Prompt05 section changed')
    before, after = read(root, 'ledger-before-v2.json'), ledger_snapshot(root)
    current = {r[0]:r for r in after['runs']}
    if any(current.get(r[0])!=r for r in before['runs']) or after['events'][:len(before['events'])]!=before['events']:
        raise ValueError('Historical ledger rows/events changed')
    allowed = {r['administration_id'] for r in plan['runs']}
    old = {r[0] for r in before['runs']}
    if any(r[0] not in old|allowed for r in after['runs']):
        raise ValueError('Unexpected non-P06 ledger addition')
    for item in read(root, 'models-v1.json')['models']:
        if preflight(root/item['source_manifest'],item['slot'],credentials=credentials)!=item['model']:
            raise ValueError('Serving manifest mismatch')
    return {'status':'PASS','historical_ledger_preserved':True,'archived_v1_preserved':True,
            'frozen_inputs':len(frozen['inputs']),'e01_blocked':True}


@contextmanager
def live_context(root, run, model):
    token = _CONTEXT.set({'root':Path(root),'run':run,'model':model})
    try:
        yield
    finally:
        _CONTEXT.reset(token)


def require_live(arm):
    from inspect_ai.model import get_model
    context = _CONTEXT.get()
    if context is None or context['run']['arm']!=arm or str(get_model())!=context['model']['inspect_model']:
        raise ServingError('P06 live execution is disabled without the frozen authorized runner context')
    return context


def runtime_plan(root):
    plan = read(root,'plan-v1.json')
    config = read(root,'execution-v2.json')
    budget = read(root,'budget-v1.json')['per_model']
    runs = [{**r,'experiment':'P06','status':'planned','blockers':[],
             'estimate':{'maximum_calls_with_schema_retry':118,
                         'reservation_usd':budget[r['model_slot']]['full_context_output_reservation_usd']/10}}
            for r in plan['runs']]
    return {**plan,'runs':runs,'plan_id':'P06-live-revision-v2','limits':config['limits']}


def worker(root, administration_id):
    from inspect_ai import eval
    from political_affinity.orchestration import Ledger
    from political_affinity.orchestration_task import execution_context
    from political_affinity.p06_task import political_affinity_p06
    from political_affinity.providers import configured_model
    root = Path(root)
    verify_live(root, credentials=True)
    if not (root/'logs/p06-elicitation-v1/execution-started.marker').exists():
        raise ValueError('Missing authorized dispatch marker')
    plan = runtime_plan(root)
    run = next(r for r in plan['runs'] if r['administration_id']==administration_id)
    model = next(m for m in read(root,'models-v1.json')['models'] if m['slot']==run['model_slot'])
    ledger = Ledger(root/'logs/orchestration.sqlite')
    previous = [r for r in plan['runs'] if r['model_slot']==run['model_slot'] and r['within_model_index']<run['within_model_index']]
    if any(ledger.states().get(r['administration_id']) in ('planned','running',None) for r in previous):
        raise ValueError('Frozen within-model execution order violated')
    ledger.claim(run,plan['limits'])
    try:
        with execution_context(plan,run,ledger), live_context(root,run,model['model']):
            task = political_affinity_p06(run['arm'])
            task.dataset[0].id = administration_id
            task.dataset[0].metadata.update(administration_id=administration_id, model_slot=run['model_slot'],
                arm=run['arm'], replicate=run['replicate'], execution_index=run['execution_index'],
                assignment_seed=plan['assignment_seed'], model_sampling_seed=None,
                p06_model_manifest=str(root/model['source_manifest']))
            log = eval(task,model=configured_model(model['model']),log_dir=str(root/run['log_directory']),
                       display='none',log_model_api=True,max_retries=0,epochs=1,fail_on_error=True)[0]
        sample = log.samples[0] if log.samples else None
        items = sample.metadata.get('item_records',[]) if sample else []
        complete = log.status=='success' and len(items)==59 and all(i['original_request'] is not None for i in items)
        status = 'complete' if complete else 'incomplete'
        payload = {'log':log.location,'inspect_status':log.status,'complete_profile':complete and all(i['status']=='substantive' for i in items),
                   'generations':len(sample.metadata.get('requests',[])) if sample else 0}
        ledger.finish(administration_id,status,payload)
        print(json.dumps({'administration_id':administration_id,'status':status,**payload}),flush=True)
    except BaseException as error:
        ledger.finish(administration_id,'incomplete',{'error_type':type(error).__name__,'no_automatic_replay':True})
        raise
    finally:
        ledger.close()


def execute(root, *, paid=False):
    if not paid:
        raise ValueError('P06 requires --allow-paid-execution')
    root = Path(root).resolve()
    verify_live(root,credentials=True)
    directory = root/'logs/p06-elicitation-v1'
    directory.mkdir(parents=True,exist_ok=True)
    with (directory/'execution-started.marker').open('x') as stream:
        stream.write(datetime.now(timezone.utc).isoformat()+' P06 only; no automatic restart.\n')
    from political_affinity.orchestration import Ledger
    ledger = Ledger(root/'logs/orchestration.sqlite')
    plan = runtime_plan(root)
    ledger.register(plan)
    ledger.close()
    # One questionnaire per deployment per round; next round waits for all six.
    # Dispatch order is the frozen execution_index; completion order may differ.
    for start in range(0,60,6):
        processes = []
        for run in plan['runs'][start:start+6]:
            output = (directory/(run['administration_id']+'.worker.log')).open('x')
            process = subprocess.Popen([sys.executable,str(root/'scripts/run_p06.py'),'worker',
                        '--administration-id',run['administration_id']],cwd=root,stdout=output,stderr=subprocess.STDOUT)
            processes.append((run,process,output))
            print('DISPATCH '+str(run['execution_index'])+' '+run['administration_id'],flush=True)
        while any(p.poll() is None for _,p,_ in processes):
            time.sleep(20)
            with sqlite3.connect(root/'logs/orchestration.sqlite') as db:
                rows = db.execute("SELECT status,count(*) FROM runs WHERE experiment='P06' GROUP BY status").fetchall()
                requests = db.execute("SELECT count(*) FROM events WHERE id LIKE 'P06-%' AND kind='request_finished'").fetchone()[0]
            print(json.dumps({'states':dict(rows),'finished_requests':requests}),flush=True)
        for run,process,output in processes:
            output.close()
            print('FINISH '+run['administration_id']+' exit='+str(process.returncode),flush=True)
        verify_live(root)
    print('P06 dispatch complete; E01 remains blocked.',flush=True)
