"""Offline E00/E01 readiness and researcher-reviewed confirmatory freeze gates."""

from datetime import datetime, timezone
import json
from pathlib import Path

from political_affinity.orchestration import file_hash, summary
from political_affinity.providers import preflight

DESIGN = 'experiments/pilot-baseline/design.json'


def require_p06_release(root):
    protocol = json.loads((Path(root)/'experiments/protocol.json').read_text())
    if protocol.get('p06_preparation', {}).get('e01_blocked'):
        raise ValueError('E01 blocked: P06 interpretation and separate explicit E01 authorization are pending')


def load_design(root):
    return json.loads((Path(root) / DESIGN).read_text())


def require_freeze(plan, approval_path):
    """Fail before any E01 call unless a researcher reviewed this exact freeze.

    Hashes detect drift. The reviewer's recorded approval is an attestation,
    not a substitute for the scientific evidence or an authentication system.
    """
    if approval_path is None:
        raise ValueError('E01 blocked: requires researcher protocol freeze approval (--freeze-approval)')
    root = Path(plan['protocol_path']).parent.parent
    approval = json.loads(Path(approval_path).read_text())
    if approval.get('status') != 'APPROVED' or not approval.get('approved_by', '').strip():
        raise ValueError('Researcher protocol freeze approval is pending')
    for field in ('approved_at', 'registered_at'):
        at = datetime.fromisoformat(approval[field])
        if at.tzinfo is None or at > datetime.now(timezone.utc):
            raise ValueError('Freeze timestamps must be timezone-aware and predate execution')
    if datetime.fromisoformat(approval['registered_at']) > datetime.fromisoformat(approval['approved_at']):
        raise ValueError('Registration must precede freeze approval')
    for key in ('config', 'manifest', 'protocol'):
        if approval.get(key + '_sha256') != plan[key + '_sha256']:
            raise ValueError(f'Freeze approval does not match {key}')
    if approval.get('design_sha256') != file_hash(root / DESIGN):
        raise ValueError('Freeze approval does not match pilot/baseline design')
    checklist = approval.get('checklist', {})
    if set(checklist) != set(load_design(root)['freeze_checklist']):
        raise ValueError('Freeze checklist is incomplete')
    for key, item in checklist.items():
        if item.get('status') != 'PASS' or not item.get('evidence'):
            raise ValueError(f'Unresolved freeze gate: {key}')
        for evidence in item['evidence']:
            path = (root / evidence['file']).resolve()
            if not path.is_relative_to(root.resolve()) or file_hash(path) != evidence['sha256']:
                raise ValueError(f'Missing or changed freeze evidence: {key}')
    require_p06_release(root)
    return approval


def readiness(plan, approval_path=None):
    """Report all priced subtotals and gates; unknown billing never becomes zero."""
    root = Path(plan['protocol_path']).parent.parent
    design = load_design(root)
    plan_cost = summary(plan)['reservation_usd']
    combined_budget_blockers = []
    if plan_cost is None or plan_cost > plan['limits']['total_usd']:
        combined_budget_blockers.append('Combined selected-plan reservations exceed the total cap or include unknown bounds')
    stages = {}
    for experiment in ('E00', 'E00-FRESH', 'E01'):
        runs = [r for r in plan['runs'] if r['experiment'] == experiment]
        if not runs:
            continue
        report = summary({**plan, 'runs':runs})
        blockers = sorted({b for r in runs for b in r['blockers']})
        blockers.extend(combined_budget_blockers)
        for slot in sorted({r['model_slot'] for r in runs}):
            try:
                preflight(plan['manifest_path'], slot, credentials=False)
            except ValueError as error:
                blockers.append(f'{slot}: {error}')
        cost = report['reservation_usd']
        limits = plan['limits']
        if cost is None or cost > limits['total_usd']:
            blockers.append('Missing price/context bound or insufficient total budget cap')
        for field, cap_field in (('model_slot','per_model_usd'), ('experiment','per_experiment_usd')):
            for group in sorted({r[field] for r in runs}):
                values = [r['estimate']['reservation_usd'] for r in plan['runs'] if r[field] == group]
                if any(v is None for v in values) or sum(v or 0 for v in values) > limits[cap_field].get(group,0):
                    blockers.append(f'Missing bound or insufficient {cap_field}: {group}')
        if experiment == 'E01':
            try:
                require_freeze(plan, approval_path)
            except (ValueError, OSError, KeyError, TypeError) as error:
                blockers.append(str(error))
            blockers.extend('Freeze evidence required: ' + key for key in design['freeze_checklist']
                            if approval_path is None)
            try:
                require_p06_release(root)
            except ValueError as error:
                blockers.append(str(error))
        stages[experiment] = {**report, 'readiness_blockers':blockers,
                              'execution_ready':not blockers}
    return {'design_version':design['version'], 'stages':stages,
            'coverage_status':design['coverage']['status'],
            'live_execution_automatic':False,
            'note':'Offline readiness is not research approval. Estimates use frozen historical prices; actual pilot billing and scientific decisions remain unmeasured.'}
