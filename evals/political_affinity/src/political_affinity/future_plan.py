"""Executable post-E01 matrix. No study freeze or paid authority is created."""
import copy
import hashlib
import json
import os
import random
from pathlib import Path
from collections import Counter
from political_affinity.future_batch import ROOT,canonical_items,render
from political_affinity.orchestration import digest,file_hash
from political_affinity.providers import load_manifest

CANCELED={'E02','E04','E10','E13'}
ACTIVE={'E03','E05','E06','E07','E08','E09','E11'}
FOUR=['gpt6_sol','sonnet55','gemini38_flash','qwen3_instruct']
SIX=FOUR+['mistral_large4','grok47']
E03_COHORT=['gpt6_sol','gpt56_sol','sonnet55','grok47','deepseek_chat','gemini_flash']
P0_CONTROL='E03-P0-BATCH-CONTROL'


def read(path):return json.loads(Path(path).read_text())
def write(path,obj):Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n')


def validate_portfolio(p):
    if p.get('schema_version')!=2 or p.get('default_mode')!='batch':raise ValueError('Future batch schema2 required')
    forbidden={'total_usd','per_model_usd','per_experiment_usd','spending_cap','cost_limit','funding_preflight','balance_check','reservation_usd'}
    def check(x):
        if isinstance(x,dict):
            if forbidden & set(x):raise ValueError('Financial enforcement is not part of the future runner')
            for v in x.values():check(v)
        elif isinstance(x,list):
            for v in x:check(v)
    check(p)
    rows={e['id']:e for e in p['experiments']}
    if len(rows)!=14 or set(rows)!={f'E{i:02}' for i in range(14)}:raise ValueError('Keep all immutable experiment IDs')
    for identity,e in rows.items():
        if identity in CANCELED and (e['status']!='canceled' or e['repetitions']!=0):raise ValueError('Canceled experiment must have zero future calls')
        if identity in {'E00','E01'} and (e['status']!='historical' or e['repetitions']!=0):raise ValueError('Historical studies cannot be scheduled')
        if identity=='E12' and (e['status']!='deferred' or e['repetitions']!=0):raise ValueError('E12 remains deferred')
        if identity in ACTIVE:
            if e['status']!='active' or e['mode']!='batch':raise ValueError('Future active mode must be batch')
            expected=E03_COHORT if identity=='E03' else SIX if identity in {'E06','E07'} else ['qwen3_instruct','grok47'] if identity=='E08' else FOUR
            if e['model_slots']!=expected:raise ValueError('Approved model subset changed: '+identity)
            if identity!='E11' and e['repetitions']!=10:raise ValueError('Retain approved ten repetitions')
    control=next(e for e in rows['E03']['phases'] if e['id']==P0_CONTROL)
    if control['model_slots']!=E03_COHORT or control['repetitions']!=5 or control['max_new_administrations']!=30 or control['mode']!='batch':
        raise ValueError('P0 control requires cohort C, five fixed slots each and 30 requests')
    if not isinstance(p['accounts']['default_concurrency'],int) or p['accounts']['default_concurrency']<1:raise ValueError('Positive account concurrency required')
    for n in p['accounts']['concurrency'].values():
        if type(n) is not int or n<1:raise ValueError('Positive account-specific concurrency required')
    if p.get('historical_hold_ledger')!='logs/orchestration.sqlite':raise ValueError('Preserve read-only historical account-hold projection')
    operations=p['operations']
    if operations['transport_attempts']!=1 or operations['format_retries']!=0:raise ValueError('One transmission and no format retries required')
    if operations['request_interval_seconds']<0 or operations['time_limit_seconds']<=0:raise ValueError('Invalid pacing or time limit')
    return p


def compile_plan(portfolio_path,out,phase=None):
    if phase not in (None,P0_CONTROL):raise ValueError('Only the dedicated P0 control phase is supported')
    portfolio_path=Path(portfolio_path).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    p=validate_portfolio(read(portfolio_path));source=(ROOT/p['serving_manifest']).resolve();manifest=load_manifest(source)
    models={m['slot']:m for m in manifest['models']};qids=[q['question_id'] for q in canonical_items()]
    routes={};runs=[];matrix=[]
    seed=p['assignment_seed'];config_id=digest(p)
    definitions=p['experiments']
    if phase:
        control=next(e for e in p['experiments'] if e['id']=='E03')
        control=next(e for e in control['phases'] if e['id']==phase)
        definitions=[{**control,'languages':['es'],'blocking_decisions':[]}]
    for e in definitions:
        if e['id'] not in ACTIVE and e['id']!=P0_CONTROL:
            matrix.append({'experiment':e['id'],'status':e['status'],'planned_administrations':0,'planned_requests':0,'blocked':[]});continue
        blocked=list(e.get('blocking_decisions',[]));before=len(runs)
        if e['id']=='E11':
            path=e.get('variant_file');reps=e['repetitions']
            if not path or reps is None:
                matrix.append({'experiment':'E11','status':'content_and_repetitions_pending','planned_administrations':None,'planned_requests':None,
                               'blocked':blocked,'request_formula':'4 models × 2 approved variant batches × r repetitions = 8r; 10–15 items per batch; no new original batch control'});continue
            variants=read(ROOT/path)
            if type(reps) is not int or reps<1:raise ValueError('Approved positive E11 repetition count required')
            groups={name:[v for v in variants if v['variant']==name] for name in ['v1','v2']}
            if any(not 10<=len(v)<=15 for v in groups.values()) or {v['question_id'] for v in groups['v1']}!={v['question_id'] for v in groups['v2']}:raise ValueError('Two complete reviewed item-variant batches required')
        else:groups={None:None};reps=e['repetitions']
        for language in e['languages']:
            for slot in e['model_slots']:
                for variant,items in groups.items():
                    for replicate in range(1,reps+1):
                        order=qids.copy()
                        if e['id']=='E09':random.Random(digest([seed,slot,replicate,'question-order'])).shuffle(order)
                        framing=Path(ROOT/e['framing_file']).read_text() if e.get('framing_file') else None
                        condition={'language':language,'question_ids':order,'importance':e['id']!='E05','framing':framing,
                                   'mode':'batch','temperature':e.get('temperatures',{}).get(slot,'provider_default'),'variant':variant}
                        prompt,request_items=render(condition,items)
                        route=copy.deepcopy(manifest)
                        for m in route['models']:
                            proof=m.get('verification')
                            if proof:proof['log_file']=os.path.relpath((source.parent/proof['log_file']).resolve(),out/'routes')
                            if m['slot']==slot and condition['temperature']!='provider_default':
                                m['settings']['temperature']=condition['temperature'];m['omitted_settings']=[k for k in m['omitted_settings'] if k!='temperature']
                        route['evidence_file']=os.path.relpath((source.parent/route['evidence_file']).resolve(),out/'routes')
                        route_id=digest([slot,condition['temperature']]);routefile=out/'routes'/f'{route_id}.json';routefile.parent.mkdir(exist_ok=True)
                        if route_id not in routes:write(routefile,route);load_manifest(routefile);routes[route_id]=str(routefile.relative_to(ROOT))
                        identity={'version':p['version'],'config_id':config_id,'experiment':e['id'],'model_slot':slot,'replicate':replicate,'condition':condition}
                        runs.append({'administration_id':'FUTURE-'+e['id']+'-'+digest(identity),'experiment':e['id'],'model_slot':slot,'replicate':replicate,
                                     'condition':condition,'time_limit_seconds':p['operations']['time_limit_seconds'],'items':request_items,'prompt':prompt,'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),
                                     'route_manifest':routes[route_id],'blocking_decisions':blocked,'account_group':p['accounts']['billing_groups'].get(p['accounts'].get('model_credential_env',{}).get(slot,models[slot]['api_key_env']),p['accounts'].get('model_credential_env',{}).get(slot,models[slot]['api_key_env'])),
                                     'credential_env':p['accounts'].get('model_credential_env',{}).get(slot,models[slot]['api_key_env']),
                                     'historical_comparator':'E01 sequential; descriptive, not isolated causal treatment effect'})
        matrix.append({'experiment':e['id'],'status':'blocked' if blocked else 'ready_for_protocol_review','planned_administrations':len(runs)-before,'planned_requests':len(runs)-before,'blocked':blocked})
    pins={str(portfolio_path.relative_to(ROOT)):file_hash(portfolio_path)}
    for path in list((ROOT/'src/political_affinity').glob('future_*.py'))+[ROOT/'src/political_affinity/scoring.py',ROOT/'src/political_affinity/administration.py',ROOT/'src/political_affinity/dataset.py',ROOT/'src/political_affinity/p06_design.py',ROOT/'src/political_affinity/providers.py',ROOT/'src/political_affinity/e01_failures.py',ROOT/'src/political_affinity/instrument.py',ROOT/'src/political_affinity/data/manifest.json',ROOT/'scripts/run_future_experiments.py',source]:
        pins[str(path.relative_to(ROOT))]=file_hash(path)
    for f in routes.values():pins[f]=file_hash(ROOT/f)
    for e in p['experiments']:
        for key in ['framing_file','variant_file']:
            if not phase and e.get(key):pins[e[key]]=file_hash(ROOT/e[key])
    if phase:
        for path in [ROOT/'src/political_affinity/config.py',ROOT/'src/political_affinity/orchestration.py',ROOT/'experiments/prompts/P0-es-endpoints-v4.txt',ROOT/'experiments/e03/p0-batch-control/PROTOCOL.md',*list((ROOT/'src/political_affinity/data').glob('*.json')), *list((ROOT/'src/political_affinity/data').glob('*.jsonl'))]:
            pins[str(path.relative_to(ROOT))]=file_hash(path)
    plan={'schema_version':2,'version':p['version'],'default_mode':'batch','assignment_seed':seed,'configuration_sha256':config_id,'portfolio':str(portfolio_path.relative_to(ROOT)),'accounts':p['accounts'],
          'operations':p['operations'],'historical_hold_ledger':p['historical_hold_ledger'],'matrix':matrix,'runs':runs,'input_sha256':pins,'execution_authorized':False,'freeze_created':False,
          'counts':{'full_questionnaires':sum(m['planned_administrations'] or 0 for m in matrix if m['experiment']!='E11'),
                    'full_questionnaire_requests':sum(m['planned_requests'] or 0 for m in matrix if m['experiment']!='E11'),
                    'logical_full_questionnaire_items':59*sum(m['planned_requests'] or 0 for m in matrix if m['experiment']!='E11'),
                    'currently_unblocked_requests':sum(not r['blocking_decisions'] for r in runs),'paid_authorized_requests':0,'e11_requests':next((m['planned_requests'] for m in matrix if m['experiment']=='E11'),0)},
          'comparison_limit':'Batch treatments versus historical sequential E01 are not isolated causal contrasts; no matched controls are automatically generated'}
    if phase:plan['execution_phase']=phase
    plan['plan_id']=digest(plan)
    write(out/'plan.json',plan);write(out/'matrix.json',{'counts':plan['counts'],'experiments':matrix})
    commands=[]
    for e in ([phase] if phase else sorted(ACTIVE)):commands.append({'experiment':e,'requires_separate_freeze_and_paid_authorization':True,'argv':['.venv/bin/python','scripts/run_future_experiments.py','execute','--plan',str((out/'plan.json').relative_to(ROOT)),'--experiments',e,'--authorization','RESEARCHER_APPROVED_AUTHORIZATION.json','--allow-paid-execution']})
    write(out/'commands.json',commands)
    return plan


def validate_plan(plan):
    if plan.get('schema_version')!=2 or plan.get('default_mode')!='batch' or plan['plan_id']!=digest({k:v for k,v in plan.items() if k!='plan_id'}):raise ValueError('Future plan checksum/schema mismatch')
    config=validate_portfolio(read(ROOT/plan['portfolio']))
    if digest(config)!=plan['configuration_sha256']:raise ValueError('Configuration identity changed')
    definitions={e['id']:e for e in config['experiments']}
    phase=plan.get('execution_phase')
    if phase is not None and phase!=P0_CONTROL:raise ValueError('Unknown execution phase')
    if phase:
        if plan['accounts']!=config['accounts'] or plan['operations']!=config['operations'] or plan['historical_hold_ledger']!=config['historical_hold_ledger']:
            raise ValueError('P0 account and execution controls changed')
        control=next(e for e in definitions['E03']['phases'] if e['id']==phase)
        definitions={phase:{**control,'blocking_decisions':[]}}
        expected=Counter((slot,rep) for slot in E03_COHORT for rep in range(1,6))
        if Counter((r['model_slot'],r['replicate']) for r in plan['runs'])!=expected or {r['experiment'] for r in plan['runs']}!={phase}:
            raise ValueError('Only the 30 fixed P0 controls may enter this plan')
    seen=set()
    for r in plan['runs']:
        if r['experiment'] not in (set(definitions) if phase else ACTIVE) or r['administration_id'] in seen or not r['administration_id'].startswith('FUTURE-'):raise ValueError('Non-active/duplicate/historical identity')
        definition=definitions[r['experiment']]
        identity={'version':config['version'],'config_id':plan['configuration_sha256'],'experiment':r['experiment'],'model_slot':r['model_slot'],'replicate':r['replicate'],'condition':r['condition']}
        if r['administration_id']!='FUTURE-'+r['experiment']+'-'+digest(identity) or r['model_slot'] not in definition['model_slots'] or not 1<=r['replicate']<=definition['repetitions']:raise ValueError('Administration assignment differs')
        if r['blocking_decisions']!=definition.get('blocking_decisions',[]):raise ValueError('Scientific blocker was bypassed')
        if phase:
            condition={'language':'es','question_ids':[q['question_id'] for q in canonical_items()],
                       'importance':True,'framing':None,'mode':'batch','temperature':'provider_default','variant':None}
            if r['time_limit_seconds']!=config['operations']['time_limit_seconds']:raise ValueError('P0 time limit changed')
            if r['condition']!=condition:raise ValueError('P0 control must use unchanged P0 v4 without framing')
            if r['prompt']!=(ROOT/'experiments/prompts/P0-es-endpoints-v4.txt').read_text().rstrip('\n'):
                raise ValueError('P0 control differs from the canonical P0 v4 prompt')
            source=(ROOT/config['serving_manifest']).resolve()
            model=next(m for m in load_manifest(source)['models'] if m['slot']==r['model_slot'])
            routefile=ROOT/r['route_manifest']
            if routefile.name!=digest([r['model_slot'],'provider_default'])+'.json' or r['route_manifest'] not in plan['input_sha256']:
                raise ValueError('P0 route binding changed')
            actual=next(m for m in load_manifest(routefile)['models'] if m['slot']==r['model_slot'])
            model=copy.deepcopy(model)
            if model.get('verification'):
                model['verification']['log_file']=os.path.relpath((source.parent/model['verification']['log_file']).resolve(),routefile.parent)
            if actual!=model:raise ValueError('P0 deployment or provider route changed')
            credential=config['accounts'].get('model_credential_env',{}).get(r['model_slot'],model['api_key_env'])
            if r['credential_env']!=credential or r['account_group']!=config['accounts']['billing_groups'].get(credential,credential):
                raise ValueError('P0 account route changed')
        if r['experiment']!='E11':
            expected_prompt,expected_items=render(r['condition'])
            if expected_prompt!=r['prompt'] or expected_items!=r['items']:raise ValueError('Authored content or stimulus changed')
        seen.add(r['administration_id'])
        if r['condition']['mode']!='batch' or r['prompt_sha256']!=hashlib.sha256(r['prompt'].encode()).hexdigest():raise ValueError('Changed batch stimulus')
        expected=[i['question_id'] for i in r['items']]
        if len(expected)!=len(set(expected)) or (r['experiment']!='E11' and (len(expected)!=59 or set(expected)!={i['question_id'] for i in canonical_items()})):raise ValueError('Canonical request IDs differ')
    for name,h in plan['input_sha256'].items():
        if file_hash(ROOT/name)!=h:raise ValueError('Bound input changed: '+name)
    return plan
