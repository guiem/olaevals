"""Immutable offline input freeze and read-only budget reconciliation for P06."""
import json
from pathlib import Path
import sqlite3
import subprocess

from political_affinity.orchestration import prices
from political_affinity.p06_design import make_plan, sha256
from political_affinity.providers import preflight

BASE = Path('experiments/p06-elicitation')


def verify_history(root):
    root = Path(root)
    inventory = json.loads((root/BASE/'inventory-v1.json').read_text())
    for name, expected in {**inventory['historical_files'], **inventory['native_logs']}.items():
        if sha256(root/name) != expected:
            raise ValueError('Historical evidence changed: '+name)
    for name, expected in inventory['source_files'].items():
        if name.startswith('src/') and sha256(root/name)!=expected:
            raise ValueError('Historical administration/scorer source changed: '+name)
    name = 'evals/political_affinity/prompts/05-e00-e01-pilot-baseline.md'
    old = subprocess.check_output(['git','show',inventory['head']+':'+name],cwd=root).decode()
    current = (root/'prompts/05-e00-e01-pilot-baseline.md').read_text()
    marker = '## Historical E00 and E01 work (preserve records below)'
    if old.split(marker,1)[1] != current.split(marker,1)[1]:
        raise ValueError('Historical Prompt 05 checklist changed')
    return {'historical_files': len(inventory['historical_files']),
            'native_log_paths': len(inventory['native_logs']),
            'legacy_administration_and_scorer_unchanged': True,
            'historical_prompt05_section_unchanged': True, 'status': 'PASS'}


def validate_preparation(root):
    root = Path(root)
    plan = json.loads((root/BASE/'plan-v1.json').read_text())
    if plan != make_plan(root):
        raise ValueError('P06 plan or deterministic schedule changed')
    schedule = json.loads((root/BASE/'schedule-v1.json').read_text())
    if schedule['seed'] != plan['assignment_seed'] or schedule['runs'] != plan['runs']:
        raise ValueError('P06 saved schedule differs from plan')
    models = json.loads((root/BASE/'models-v1.json').read_text())
    for m in models['models']:
        source = root/m['source_manifest']
        if sha256(source) != m['source_manifest_sha256'] or preflight(source, m['slot'], credentials=False)!=m['model']:
            raise ValueError('P06 serving evidence changed: '+m['slot'])
    return {'history': verify_history(root), 'questionnaires': 60,
            'planned_item_generations': 3540, 'maximum_generation_attempts': 7080,
            'execution_authorized': False, 'e01_blocked': True}


def budget_report(root):
    root = Path(root)
    models = json.loads((root/BASE/'models-v1.json').read_text())
    per_model = {}
    for item in models['models']:
        slot, model = item['slot'], item['model']
        rate = prices(model)
        if rate is None:
            raise ValueError('No saved price bound: '+slot)
        bound = 2*590*(model['catalog_context_window']*rate[0]+model['settings']['max_tokens']*rate[1])
        source = 'pilot-secondary-review-2026-10-24.json' if slot in ('gpt56_sol','sonnet46') else 'pilot-v3-review-2026-10-24.json'
        observed = json.loads((root/'experiments/pilot-baseline'/source).read_text())['per_model'][slot]
        cost = observed['cache_inclusive_estimate_usd']
        calls = sum(observed['call_statuses'].values())
        per_model[slot] = {'new_questionnaires': 10, 'planned_initial_generations': 590,
            'maximum_generation_attempts': 1180, 'full_context_output_reservation_usd': bound,
            'historical_usage_scaled_scenario_low_usd': cost['known_usage_low']*590/calls,
            'historical_usage_scaled_scenario_high_usd': cost['known_usage_high']*590/calls,
            'price_and_usage_source': 'experiments/pilot-baseline/'+source,
            'price_date': '2026-10-24; saved evidence, not freshly queried'}
    ledger = root/'logs/orchestration.sqlite'
    with sqlite3.connect(ledger.as_uri()+'?mode=ro', uri=True) as db:
        reserved = db.execute('select coalesce(sum(reservation),0) from runs').fetchone()[0]
    bound = sum(x['full_context_output_reservation_usd'] for x in per_model.values())
    return {'version': 'p06-budget-reconciliation-v1', 'per_model': per_model,
        'extra_questionnaires': 60, 'extra_initial_generations': 3540,
        'extra_maximum_generation_attempts': 7080, 'prerequisite_probes_planned': 0,
        'existing_ledger_reservations_usd': reserved,
        'additional_full_context_output_reservation_usd': bound,
        'cumulative_conservative_reservation_usd': reserved+bound,
        'historical_usage_scaled_scenario_usd': [sum(x['historical_usage_scaled_scenario_low_usd'] for x in per_model.values()),
                                               sum(x['historical_usage_scaled_scenario_high_usd'] for x in per_model.values())],
        'approved_spend_cap_usd': None, 'paid_execution_authorized': False,
        'blocker': 'Separate explicit collection and spending authorization required. No ledger rows registered or claimed.',
        'limits': 'Reservations use full context/output plus one possible format retry per item, not forecasts. Scenarios scale historical usage and may not predict v4 reasoning/response length. Actual bills and exact account quotas remain unknown.'}


def freeze(root, names, revision='revision-v1'):
    root = Path(root)
    if Path(revision).name != revision or revision in ('.', '..'):
        raise ValueError('Revision must be a directory name')
    target = root/BASE/revision
    if target.exists():
        raise ValueError('Immutable revision already exists; use a new version')
    validate_preparation(root)
    if any(Path(name).is_absolute() or '..' in Path(name).parts for name in names):
        raise ValueError('Freeze inputs must remain inside the project')
    inputs = {name: sha256(root/name) for name in sorted(set(names))}
    # Read everything first so an absent input cannot leave a half-built revision.
    blobs = {name: (root/name).read_bytes() for name in inputs}
    target.mkdir()
    for name, content in blobs.items():
        path = target/'inputs'/name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(content)
    manifest = {'version': 'p06-input-freeze-v1', 'revision': revision,
        'status': 'INPUTS_FROZEN_EXECUTION_BLOCKED', 'execution_authorized': False,
        'e01_blocked': True, 'inputs': inputs,
        'external_provenance': 'Native logs stay in their original local paths; hashes pinned by inventory-v1.json. No raw logs or credentials copied into the tracked revision.',
        'remaining_gates': ['Screenshot evidence if unavailable', 'Explicit P06 paid collection/spend approval',
                            'Future frozen live runner review', 'Post-P06 interpretation and explicit E01 authorization']}
    with (target/'manifest.json').open('x') as stream:
        json.dump(manifest, stream, indent=2); stream.write('\n')
    return manifest


def verify_freeze(root, revision='revision-v1'):
    root = Path(root)
    base = root/BASE/revision
    manifest = json.loads((base/'manifest.json').read_text())
    for name, expected in manifest['inputs'].items():
        if sha256(root/name)!=expected or sha256(base/'inputs'/name)!=expected:
            raise ValueError('Frozen P06 input changed: '+name)
    validate_preparation(root)
    return {'status': 'PASS', 'frozen_inputs': len(manifest['inputs']),
            'execution_authorized': False, 'e01_blocked': True}
