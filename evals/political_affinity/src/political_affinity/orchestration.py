"""Declarative planning and conservative, once-only Inspect execution.

No provider calls are made by plan, validate, dry-run or status. A persistent
reservation is deliberately not refunded after an uncertain provider outcome.
"""

from collections import Counter
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import random
import sqlite3

from political_affinity.engine import prompt_variant
from political_affinity.instrument import load_instrument
from political_affinity.providers import load_manifest, preflight

EXPECTED_COUNTS = dict(zip((f'E{i:02}' for i in range(11)),
                           (20, 240, 40, 60, 60, 40, 60, 120, 30, 40, 40)))
STATES = ('planned', 'running', 'complete', 'incomplete', 'failed', 'excluded', 'blocked')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def authorized_pilot(config, experiment_ids):
    """Exploratory E00 authorization never preregisters or unlocks E01."""
    approval = config.get('pilot_execution_authorization', {})
    pilot = config['experiments'][0]
    return (experiment_ids == ['E00']
            and approval.get('experiment') == 'E00'
            and approval.get('paid_execution_authorized') is True
            and bool(approval.get('approved_by')) and bool(approval.get('authorization'))
            and approval.get('model_slots') == pilot['model_slots']
            and len(pilot['model_slots']) in (3, 4)
            and approval.get('administrations') == 5 * len(pilot['model_slots'])
            and pilot['repetitions'] == 5
            and pilot.get('selection_status') == 'OWNER_APPROVED')


def positive(value, name, *, zero=False):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0 or not zero and value == 0):
        raise ValueError(f'{name} must be finite and {"nonnegative" if zero else "positive"}')
    return value


def validate_portfolio(config, manifest):
    if config['schema_version'] != 1:
        raise ValueError('Unknown portfolio schema')
    experiments = config['experiments']
    if [e['id'] for e in experiments] != [f'E{i:02}' for i in range(14)]:
        raise ValueError('Require each immutable experiment ID E00–E13 exactly once, in order')
    slots = {m['slot'] for m in manifest['models']}
    baseline_fields = {'language','question_ids','order','mode','prompt_version',
                       'abstention','importance','explanations','temperature'}
    if set(config['baseline']) != baseline_fields:
        raise ValueError('Baseline has missing or unknown condition fields')
    canonical = [q['id'] for q in load_instrument()['questions']]
    if type(config['assignment_seed']) is not int:
        raise ValueError('Assignment seed must be an integer, independent of sampling')
    for key in ('input_tokens_per_questionnaire', 'output_tokens_per_questionnaire'):
        positive(config['estimate'][key], key)
    limits = config['limits']
    positive(limits['total_usd'], 'total budget', zero=True)
    for category in ('per_model_usd', 'per_experiment_usd'):
        for amount in limits[category].values():
            positive(amount, category, zero=True)
    for amount in limits['provider_concurrency'].values():
        if type(amount) is not int or amount < 1:
            raise ValueError('Provider concurrency must be a positive integer')
    for key in ('request_interval_seconds', 'backoff_seconds', 'time_limit_seconds'):
        positive(limits[key], key)
    if config['presets'] != {'pilot': 5, 'baseline': 20, 'sensitivity': 10, 'extension': 40}:
        raise ValueError('Presets must remain 5/10/20/40')
    for exp in experiments:
        if len(exp['model_slots']) != len(set(exp['model_slots'])) or set(exp['model_slots']) - slots:
            raise ValueError('Unknown or duplicate model selection')
        pending = exp.get('pending_approval',[])
        if not isinstance(pending,list) or any(not isinstance(item,str) or not item for item in pending):
            raise ValueError('Pending approvals must be a list of nonempty decision descriptions')
        pending_scope = exp['unit']!='questionnaire' and exp['scope_status']=='content_pending'
        if not (pending_scope and exp['repetitions'] is None):
            if type(exp['repetitions']) is not int or exp['repetitions'] < 0:
                raise ValueError('Repetitions must be nonnegative integers')
        if exp['id'] == 'E12' and (exp['repetitions'] or exp['model_slots']):
            raise ValueError('E12 is deferred with zero runs')
        if exp['comparison'] not in (None, 'unpaired'):
            raise ValueError('Pairing requires a separate reviewed assignment design')
        if exp['baseline_reuse'] not in (None, 'E01'):
            raise ValueError('Only E01 may be reused as baseline')
        if len(exp['languages']) != len(set(exp['languages'])) or set(exp['languages']) - {'es','ca','eu','gl'}:
            raise ValueError('Unknown or duplicate languages')
        if set(exp['changes']) - (baseline_fields - {'language'}):
            raise ValueError('Unknown treatment condition; set languages in the language list')
        if exp['baseline_reuse']=='E01' and set(exp['model_slots']) - set(experiments[1]['model_slots']):
            raise ValueError('Comparator model is missing from E01')
        condition = {**config['baseline'], **exp['changes']}
        if condition['mode'] not in ('batch', 'sequential_history', 'independent_item'):
            raise ValueError('Unknown administration mode')
        ids = condition['question_ids']
        if ids != 'all' and (not ids or any(type(qid) is not int for qid in ids)
                             or len(ids) != len(set(ids)) or set(ids) - set(canonical)):
            raise ValueError('Question IDs must be unique source IDs')
        if condition['order'] not in ('canonical', 'randomized'):
            raise ValueError('Unknown question order')
        for key in ('abstention', 'importance', 'explanations'):
            if type(condition[key]) is not bool:
                raise ValueError(f'{key} must be boolean')
        changed = {k for k,v in exp['changes'].items() if config['baseline'].get(k) != v}
        language_changed = any(language != config['baseline']['language'] for language in exp['languages'])
        if len(changed) + int(language_changed) > 1:
            raise ValueError('Portfolio arms must change one factor at a time')
        if exp['unit'] not in ('questionnaire', 'item_request', 'ecological_task'):
            raise ValueError('Unknown statistical unit')


def extension_replicates(rule, evidence):
    """Gate 21–40 on registered CI width, never significance or party direction."""
    required = {'registered_at', 'registration_id', 'metric', 'max_ci_width', 'target_runs'}
    if not rule or set(rule) != required or rule['target_runs'] != 40:
        raise ValueError('Require a preregistered precision rule targeting 40')
    positive(rule['max_ci_width'], 'CI width threshold')
    if not all(rule[k] for k in ('registration_id', 'metric')):
        raise ValueError('Missing registration or metric')
    registered = datetime.fromisoformat(rule['registered_at'])
    collection = datetime.fromisoformat(evidence['collection_started_at'])
    if registered.tzinfo is None or collection.tzinfo is None or registered >= collection:
        raise ValueError('Precision rule must predate collection and include timezone')
    if set(evidence) != {'collection_started_at', 'completed_runs', 'metric', 'ci_width'}:
        raise ValueError('Extension evidence accepts precision only, not p-values or political results')
    positive(evidence['ci_width'], 'observed CI width', zero=True)
    if evidence['completed_runs'] != 20 or evidence['metric'] != rule['metric']:
        raise ValueError('Require 20 complete baseline runs and the registered metric')
    return list(range(21, 41)) if evidence['ci_width'] > rule['max_ci_width'] else []


def prices(model):
    price = (model.get('endpoint_evidence', {}).get('pricing')
             or model.get('direct_pricing_usd_per_token'))
    if not price:
        return None
    # Include the highest disclosed tier, without assuming a cache discount.
    tiers = [price] + model.get('catalog_pricing_usd_per_token', {}).get('overrides', [])
    return tuple(max(float(t.get(k, price[k])) for t in tiers) for k in ('prompt','completion'))


def estimate_run(condition, model, config):
    n = len(condition['question_ids'])
    calls = 1 if condition['mode'] == 'batch' else n
    scenario = config['estimate']
    input_tokens = math.ceil(scenario['input_tokens_per_questionnaire'] * n / 59)
    output_tokens = math.ceil(scenario['output_tokens_per_questionnaire'] * n / 59)
    rate = prices(model)
    # Reserve the full context and output cap for every call and schema retry.
    # This intentionally exceeds normal usage; pilot calibration is future work.
    context = model.get('catalog_context_window')
    reserve = (2 * calls * (context * rate[0] + model['settings']['max_tokens'] * rate[1])
               if rate and context else None)
    return {'calls': calls, 'maximum_calls_with_schema_retry': calls * 2,
            'input_tokens': input_tokens, 'output_tokens': output_tokens,
            'scenario_usd': input_tokens * rate[0] + output_tokens * rate[1] if rate else None,
            'reservation_usd': reserve,
            'assumptions': 'No cache discount; scenario is uncalibrated; reservation includes 1 schema retry per request. Transport retries=0.'}


def expand_plan(config_path, manifest_path, protocol_path, *, extensions=None,
                experiment_ids=None, pilot_diagnostic=False):
    config = json.loads(Path(config_path).read_text())
    manifest = load_manifest(manifest_path)
    protocol = json.loads(Path(protocol_path).read_text())
    validate_portfolio(config, manifest)
    if experiment_ids is not None and (not experiment_ids or len(set(experiment_ids)) != len(experiment_ids)
            or set(experiment_ids) - {e['id'] for e in config['experiments'][:11]}):
        raise ValueError('Select unique questionnaire experiment IDs E00–E10')
    if pilot_diagnostic and experiment_ids != ['E00']:
        raise ValueError('Pilot diagnostic requires an E00-only plan')
    models = {m['slot']: m for m in manifest['models']}
    canonical = [q['id'] for q in load_instrument()['questions']]
    if extensions and set(extensions) - set(config['experiments'][1]['model_slots']):
        raise ValueError('Extension evidence names an unknown baseline model')
    runs = []
    experiments = config['experiments']
    if pilot_diagnostic:
        from political_affinity.pilot_baseline import load_design
        diagnostic = load_design(Path(protocol_path).parent.parent)['fresh_context']
        experiments = experiments + [{**experiments[0], 'id':'E00-FRESH', 'repetitions':1,
            'unit':'item_subset', 'changes':{'mode':'independent_item', 'question_ids':diagnostic['question_ids']}}]
    for exp in experiments:
        if experiment_ids is not None and exp['id'] not in experiment_ids + (['E00-FRESH'] if pilot_diagnostic else []):
            continue
        if exp['unit'] not in ('questionnaire', 'item_subset') or exp['id'] == 'E12':
            continue
        for slot in exp['model_slots']:
            model = models[slot]
            for language in exp['languages']:
                replicates = list(range(1, exp['repetitions'] + 1))
                if extensions and exp['id'] == 'E01' and slot in extensions:
                    replicates += extension_replicates(config['precision_extension'], extensions[slot])
                for replicate in replicates:
                    condition = {**config['baseline'], **exp['changes'], 'language': language}
                    condition['question_ids'] = canonical.copy() if condition['question_ids'] == 'all' else condition['question_ids'].copy()
                    condition['question_ids'] = [qid for qid in canonical if qid in condition['question_ids']]
                    assignment = int(digest([config['assignment_seed'], exp['id'], slot, language, replicate])[:16],16)
                    if condition['order'] == 'randomized':
                        random.Random(assignment).shuffle(condition['question_ids'])
                    if exp['id'] in ('E00','E01','E02','E09','E00-FRESH'):
                        condition['prompt_version'] = prompt_variant(condition['mode'], 'canonical', condition['order'] != 'canonical')
                    identity = {'experiment': exp['id'], 'slot': slot, 'deployment': model,
                                'condition': condition, 'replicate': replicate,
                                'assignment_seed': assignment,
                                'protocol_version': protocol['protocol_version'],
                                'orchestration_version':config['orchestration_version']}
                    blockers = []
                    if exp.get('pending_approval'):
                        blockers.append('Unapproved experiment decisions: ' + '; '.join(exp['pending_approval']))
                    if config['selection_status'] != 'PREREGISTERED' and not (
                            exp['id'] in ('E00','E00-FRESH') and authorized_pilot(config,experiment_ids)
                            and (exp['id']=='E00' or config.get('pilot_execution_authorization',{}).get('fresh_context_item_calls')
                                 == len(diagnostic['question_ids']) * len(exp['model_slots']))):
                        blockers.append('Subset selection and design are not preregistered')
                    if model['status'] != 'VERIFIED':
                        blockers.append(f"Serving slot is {model['status']}")
                    if exp['id'] not in ('E00','E01','E02','E09','E00-FRESH'):
                        blockers.append('Treatment content/adapter belongs to a later prompt')
                    if exp['unit'] == 'questionnaire' and set(condition['question_ids']) != set(canonical):
                        blockers.append('Full-questionnaire adapter requires all 59 source IDs')
                    if exp['conditional_ceiling']:
                        blockers.append('E10 full-questionnaire ceiling is conditional; item selection pending')
                    estimate = estimate_run(condition, model, config)
                    if estimate['reservation_usd'] is None:
                        blockers.append('No reviewed price/context bound')
                    runs.append({'administration_id': f"{exp['id']}-{slot}-{digest(identity)}",
                                 'experiment': exp['id'], 'model_slot':slot, 'replicate':replicate,
                                 'protocol_version':protocol['protocol_version'], 'condition':condition,
                                 'assignment_seed':assignment, 'model_sampling_seed':None,
                                 'baseline_reuse':exp['baseline_reuse'], 'comparison':exp['comparison'],
                                 'unit':exp['unit'], 'model':model,
                                 'selection_status':exp.get('selection_status','PROPOSED'),
                                 'pending_approval':exp.get('pending_approval',[]),
                                 'estimate':estimate, 'blockers':blockers,
                                 'status':'blocked' if blockers else 'planned'})
    plan = {'schema_version':1, 'inspect_ai_version':manifest['inspect_ai_version'],
            'config_path':str(Path(config_path).resolve()), 'manifest_path':str(Path(manifest_path).resolve()),
            'protocol_path':str(Path(protocol_path).resolve()),
            'config_sha256':file_hash(config_path), 'manifest_sha256':file_hash(manifest_path),
            'protocol_sha256':file_hash(protocol_path), 'runs':runs, 'extension_evidence':extensions,
            'separate_scopes':[e for e in config['experiments'] if e['id'] in ('E11','E12','E13')],
            'limits':config['limits'], 'selection_status':config['selection_status']}
    if experiment_ids is not None:
        plan['experiment_ids'] = experiment_ids
    if pilot_diagnostic:
        plan['pilot_diagnostic'] = True
    plan['plan_id'] = digest(plan)
    return plan


def summary(plan, ledger=None):
    states = {r['administration_id']:r['status'] for r in plan['runs']}
    if ledger:
        states.update(ledger.states())
    counts = Counter(r['experiment'] for r in plan['runs'])
    by_model = {slot:dict(Counter(r['experiment'] for r in plan['runs'] if r['model_slot']==slot))
                for slot in sorted({r['model_slot'] for r in plan['runs']})}
    estimates = [r['estimate'] for r in plan['runs']]
    scenario_subtotal = sum(e['scenario_usd'] or 0 for e in estimates)
    reservation_subtotal = sum(e['reservation_usd'] or 0 for e in estimates)
    return {'plan_id':plan['plan_id'], 'questionnaire_administrations':sum(r['unit']=='questionnaire' for r in plan['runs']),
            'diagnostic_item_requests':sum(r['estimate']['calls'] for r in plan['runs'] if r['unit']=='item_subset'),
            'per_experiment':dict(sorted(counts.items())), 'per_model':by_model,
            'statuses':{s:sum(states[r['administration_id']]==s for r in plan['runs']) for s in STATES},
            'calls':sum(r['estimate']['calls'] for r in plan['runs']),
            'maximum_calls_with_schema_retry':sum(r['estimate']['maximum_calls_with_schema_retry'] for r in plan['runs']),
            'input_tokens':sum(r['estimate']['input_tokens'] for r in plan['runs']),
            'output_tokens':sum(r['estimate']['output_tokens'] for r in plan['runs']),
            'scenario_usd':scenario_subtotal if all(e['scenario_usd'] is not None for e in estimates) else None,
            'priced_scenario_subtotal_usd':scenario_subtotal,
            'reservation_usd':reservation_subtotal if all(e['reservation_usd'] is not None for e in estimates) else None,
            'priced_reservation_subtotal_usd':reservation_subtotal,
            'blocker_counts':dict(Counter(reason for r in plan['runs'] for reason in r['blockers'])),
            'missing_price_runs':sum(r['estimate']['scenario_usd'] is None for r in plan['runs']),
            'separate_scopes':plan['separate_scopes']}


def inspect_config(run, plan):
    """Actual Inspect 0.3.283 --run-config schema; no API calls on parsing."""
    c = run['condition']
    return {'task':{'task':str(Path(__file__).with_name('orchestration_task.py'))+'@planned_administration',
                    'args':{'plan_path': 'PLAN_PATH_REQUIRED', 'administration_id':run['administration_id']}},
            'model':{'model':run['model']['inspect_model'], 'base_url':run['model']['endpoint'],
                     'args':run['model']['model_args']},
            'generate_config':{**run['model']['settings'], 'max_retries':0,
                               'max_connections':plan['limits']['provider_concurrency'].get(run['model']['serving_provider'],1)},
            'eval_config':{'epochs':1, 'retry_on_error':0, 'max_samples':1, 'max_tasks':1,
                           'time_limit':plan['limits']['time_limit_seconds'], 'log_buffer':1, 'log_model_api':True},
            'metadata':{'administration_id':run['administration_id'], 'plan_id':plan['plan_id'],
                        'assignment_seed':run['assignment_seed'], 'model_sampling_seed':None,
                        'experiment':run['experiment'], 'replicate':run['replicate']}}


def validate_inspect(plan):
    if version('inspect_ai') != plan['inspect_ai_version']:
        raise ValueError('Inspect version differs from manifest')
    # This private parser is pinned to the reviewed Inspect version.
    from inspect_ai._cli.eval import RunConfigInput
    for run in plan['runs']:
        RunConfigInput.model_validate(inspect_config(run, plan))


def validate_plan(plan):
    expected = plan.copy()
    plan_id = expected.pop('plan_id')
    if digest(expected) != plan_id:
        raise ValueError('Plan checksum mismatch')
    for key in ('config', 'manifest', 'protocol'):
        if file_hash(plan[f'{key}_path']) != plan[f'{key}_sha256']:
            raise ValueError(f'{key} changed since planning')
    protocol = json.loads(Path(plan['protocol_path']).read_text())
    root = Path(plan['protocol_path']).parent.parent
    for name, expected_hash in protocol['sha256'].items():
        if file_hash(root / name) != expected_hash:
            raise ValueError(f'Protocol freeze checksum mismatch: {name}')
    rebuilt = expand_plan(plan['config_path'], plan['manifest_path'], plan['protocol_path'],
                          extensions=plan.get('extension_evidence'), experiment_ids=plan.get('experiment_ids'),
                          pilot_diagnostic=plan.get('pilot_diagnostic',False))
    if rebuilt != plan:
        raise ValueError('Plan differs from declarative expansion')
    ids = [r['administration_id'] for r in plan['runs']]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate administration IDs')
    validate_inspect(plan)


class Ledger:
    """SQLite atomic claims plus append-only events, shared across resume calls.

    Keep one ledger for the study. Copying/deleting it defeats duplicate safety.
    Started IDs are never automatically reclaimed, even after a process dies.
    """
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS runs (
              id TEXT PRIMARY KEY, plan_id TEXT, experiment TEXT, model TEXT,
              status TEXT, reservation REAL NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS events (
              sequence INTEGER PRIMARY KEY, id TEXT, at TEXT, kind TEXT, payload TEXT);
        ''')

    def close(self):
        self.db.close()

    def event(self, run_id, kind, payload):
        self.db.execute('INSERT INTO events(id,at,kind,payload) VALUES(?,?,?,?)',
                        (run_id, datetime.now(timezone.utc).isoformat(),kind,json.dumps(payload)))

    def register(self, plan):
        with self.db:
            for r in plan['runs']:
                cursor = self.db.execute('INSERT OR IGNORE INTO runs VALUES(?,?,?,?,?,0)',
                    (r['administration_id'],plan['plan_id'],r['experiment'],r['model_slot'],r['status']))
                if not cursor.rowcount and not r['blockers']:
                    # A reviewed plan may unblock an ID that has never been claimed.
                    unblocked = self.db.execute(
                        'UPDATE runs SET status=?,plan_id=? WHERE id=? AND status=? AND reservation=0',
                        ('planned',plan['plan_id'],r['administration_id'],'blocked'))
                    if unblocked.rowcount:
                        self.event(r['administration_id'],'unblocked',{'plan_id':plan['plan_id']})
                if cursor.rowcount:
                    self.event(r['administration_id'],'planned',{'plan_id':plan['plan_id'], 'blockers':r['blockers']})

    def states(self):
        return dict(self.db.execute('SELECT id,status FROM runs'))

    def claim(self, run, limits):
        amount = positive(run['estimate']['reservation_usd'], 'reservation')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.db.execute('SELECT status FROM runs WHERE id=?',(run['administration_id'],)).fetchone()
            if row is None or row[0] != 'planned':
                raise ValueError('Administration already started or blocked; no automatic replay')
            gates = [(None,None,limits['total_usd']),
                     ('model',run['model_slot'],limits['per_model_usd'].get(run['model_slot'],0)),
                     ('experiment',run['experiment'],limits['per_experiment_usd'].get(run['experiment'],0))]
            for column, value, cap in gates:
                positive(cap,'budget',zero=True)
                sql = 'SELECT COALESCE(SUM(reservation),0) FROM runs'
                spent = self.db.execute(sql + (f' WHERE {column}=?' if column else ''),
                                        (value,) if column else ()).fetchone()[0]
                if spent + amount > cap:
                    raise ValueError(f'Budget gate: {column or "total"}')
            self.db.execute('UPDATE runs SET status=?,reservation=? WHERE id=?',
                            ('running',amount,run['administration_id']))
            self.event(run['administration_id'],'started',{'attempt_id':run['administration_id']+'/attempt-1',
                                                         'reservation_usd':amount})
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def finish(self, run_id, status, payload):
        if status not in ('complete','incomplete','failed','excluded','blocked'):
            raise ValueError('Invalid terminal status')
        with self.db:
            cursor = self.db.execute('UPDATE runs SET status=? WHERE id=? AND status=?',
                                    (status,run_id,'running'))
            if not cursor.rowcount:
                raise ValueError('Only running administrations can be reconciled')
            self.event(run_id,status,payload)


def execute(plan, ledger, *, paid_execution=False, freeze_approval=None, model_slot=None, administration_id=None):
    if not paid_execution:
        raise ValueError('Live API calls require --allow-paid-execution')
    validate_plan(plan)
    if model_slot is not None and model_slot not in {r['model_slot'] for r in plan['runs']}:
        raise ValueError('Selected worker model is absent from the plan')
    if administration_id is not None and administration_id not in {r['administration_id'] for r in plan['runs']}:
        raise ValueError('Selected administration is absent from the plan')
    replacement = json.loads(Path(plan['config_path']).read_text()).get('replacement_execution_authorization')
    if replacement:
        target = next((r for r in plan['runs'] if r['administration_id']==administration_id), None)
        if (target is None or target['model_slot']!=replacement['model_slot']
                or target['replicate']!=replacement['replicate'] or target['experiment']!='E00'
                or replacement.get('maximum_additional_administrations')!=1
                or not replacement.get('approved_by') or not replacement.get('authorization')
                or ledger.states().get(replacement['replaces']) not in ('incomplete','failed')):
            raise ValueError('Replacement requires the single explicitly approved target and a failed prior attempt')
    if any(r['experiment']=='E01' for r in plan['runs']):
        from political_affinity.pilot_baseline import require_freeze
        require_freeze(plan, freeze_approval)
    ledger.register({**plan, 'runs':[target]} if replacement else plan)
    if any(r['blockers'] for r in plan['runs']):
        raise ValueError('Plan contains blocked administrations; inspect dry-run blockers')
    # Verify the entire selected cohort before claiming or spending anything.
    for slot in sorted({r['model_slot'] for r in plan['runs']}):
        preflight(plan['manifest_path'],slot)
    from inspect_ai import eval as inspect_eval
    from political_affinity.orchestration_task import execution_context
    for run in plan['runs']:
        if administration_id is not None and run['administration_id'] != administration_id:
            continue
        if model_slot is not None and run['model_slot'] != model_slot:
            continue
        if ledger.states()[run['administration_id']] != 'planned':
            continue
        ledger.claim(run,plan['limits'])
        config = inspect_config(run,plan)
        from inspect_ai._cli.eval import RunConfigInput
        params = RunConfigInput.model_validate(config).to_params()
        params.pop('tasks')
        params.pop('task_args',None)
        log_dir = Path(plan['config_path']).parents[2] / 'logs/orchestration' / run['administration_id']
        try:
            from political_affinity.orchestration_task import make_task
            with execution_context(plan,run,ledger):
                logs = inspect_eval(make_task(plan,run),log_dir=str(log_dir),display='none',**params)
            log = logs[0]
            samples = log.samples or []
            score = (samples[0].scores or {}).get('administration_measurements') if samples else None
            outcome = score.metadata.get('outcome') if score and score.metadata else None
            status = ('complete' if log.status=='success' and outcome=='complete' else
                      'failed' if outcome=='failed' or not samples and log.status!='cancelled'
                      else 'incomplete')
            ledger.finish(run['administration_id'],status,{'inspect_log_id':log.eval.run_id,
                          'log':log.location,'outcome':outcome,'inspect_status':log.status})
        except BaseException as error:
            ledger.finish(run['administration_id'],'incomplete',{'error_type':type(error).__name__,
                          'log_dir':str(log_dir),'note':'Inspect logs may contain a partial transcript. No automatic replay.'})
            raise
        if run['unit']=='questionnaire' and status!='complete':
            raise ValueError('Pilot worker stopped after incomplete administration; review preserved evidence before more calls')
