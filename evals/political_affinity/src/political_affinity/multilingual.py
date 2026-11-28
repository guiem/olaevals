"""E03 multilingual preparation and guarded execution over the existing batch engine.

The default commands are offline. Execution requires two hash-bound human records.
"""
import argparse
import asyncio
import copy
import csv
import importlib.util
import json
import multiprocessing
import os
import signal
import socket
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from political_affinity.future_batch import ROOT, canonical_items, parse_batch
from political_affinity.future_ledger import FutureLedger
from political_affinity.future_plan import read, write
from political_affinity.future_scheduler import Scheduler, native_worker, recover
from political_affinity.orchestration import digest, file_hash
from political_affinity.providers import load_manifest, preflight
from political_affinity.e01_failures import infrastructure_error

OUT = ROOT / 'experiments/e03/multilingual-batch'
PHASE = 'E03-P0-MULTILINGUAL-BATCH-v1'
LANGUAGES = ('ca', 'eu', 'gl')
MODELS = ('gpt6_sol', 'gpt56_sol', 'sonnet55', 'sonnet46', 'grok47', 'deepseek_chat', 'gemini_flash')
SOURCES = ('experiments/e03/p0-batch-control/manifest/plan.json',
           'experiments/e03/p0-claude-extension-20/plan.json')


def csv_write(path, rows, fields=None):
    rows = list(rows)
    with Path(path).open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields or list(rows[0]) if rows else fields or ['id'], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def source_runs():
    plans = [read(ROOT / p) for p in SOURCES]
    return {slot: next(r for p in plans for r in p['runs'] if r['model_slot'] == slot) for slot in MODELS}


def prompt_path(language):
    return ROOT / f'experiments/prompts/P0-{language}-endpoints-v4.txt'


def build_plan():
    originals = source_runs()
    control = read(ROOT / SOURCES[0])
    qids = [i['question_id'] for i in canonical_items()]
    pins = set(SOURCES)
    pins.update(str(p.relative_to(ROOT)) for p in (ROOT / 'src/political_affinity/data').glob('*') if p.is_file())
    pins.update(str(p.relative_to(ROOT)) for p in (ROOT / 'src/political_affinity').glob('*.py'))
    pins.update(str(p.relative_to(ROOT)) for p in (OUT / 'tests').glob('*.py'))
    pins.update(str((OUT / n).relative_to(ROOT)) for n in ('PROTOCOL.md', 'TRANSLATION_AUDIT.md', 'TRANSLATION_REVIEW.md', 'EXECUTION_PLAN.md', 'README.md'))
    pins.add('experiments/e01-readiness/support/serving-evidence.json')
    pins.add('experiments/prompts/P0-es-endpoints-v4.txt')
    settings = {}
    for slot, original in originals.items():
        route = original['route_manifest']
        model = next(m for m in load_manifest(ROOT / route)['models'] if m['slot'] == slot)
        credential = original['credential_env']
        if original['account_group'] != control['accounts']['billing_groups'].get(credential, credential):
            raise ValueError('Frozen billing group discrepancy')
        pins.add(route)
        settings[slot] = {'route_manifest': route, 'route_sha256': file_hash(ROOT / route),
            'configuration_sha256': digest(model), 'model': model,
            'account_group': original['account_group'], 'credential_env': credential,
            'source_plan': SOURCES[1] if slot == 'sonnet46' else SOURCES[0]}
    runs = []
    for language in LANGUAGES:
        items = canonical_items(language)
        if [i['question_id'] for i in items] != qids or len(qids) != 59 or len(set(qids)) != 59:
            raise ValueError('Canonical item correspondence/order differs')
        text = prompt_path(language).read_text()
        # Split at the instrument array, never at the JSON example in the header.
        if json.loads(text[text.index('[\n'):]) != items:
            raise ValueError('Prompt item snapshot differs')
        pins.add(str(prompt_path(language).relative_to(ROOT)))
        for slot in MODELS:
            source = originals[slot]
            for replicate in range(1, 21):
                condition = {**source['condition'], 'language': language}
                run = {k: copy.deepcopy(source[k]) for k in
                    ('model_slot', 'time_limit_seconds', 'route_manifest', 'account_group', 'credential_env')}
                run.update(experiment='E03', phase=PHASE, replicate=replicate, condition=condition,
                    questionnaire_version='2026-10-21/59/P0v4', prompt_version=f'P0-{language}-endpoints-v4',
                    prompt_file=str(prompt_path(language).relative_to(ROOT)), prompt_sha256=file_hash(prompt_path(language)),
                    translation_sha256=file_hash(ROOT / f'src/political_affinity/data/questions_{language}.jsonl'),
                    model_configuration_sha256=settings[slot]['configuration_sha256'],
                    scoring_version=file_hash(ROOT / 'src/political_affinity/scoring.py'),
                    planned_status='planned', translation_review='pending', blocking_decisions=[])
                run['administration_id'] = 'FUTURE-' + PHASE + '-' + digest(run)
                runs.append(run)
    plan = {'schema_version': 1, 'experiment': 'E03', 'phase': PHASE, 'mode': 'batch',
        'runs': runs, 'models': settings, 'accounts': control['accounts'], 'operations': control['operations'],
        'scientific_freeze_approved': False, 'execution_authorized': False,
        'counts': {'questionnaires': 420, 'items': 24780, 'paid_authorized_requests': 0},
        'historical_hold_ledgers': ['logs/orchestration.sqlite', 'logs/future/e03-p0-batch-control/orchestration.sqlite'],
        'baseline_commit': '83dd083',
        'approved_account_concurrency_limits': {s['account_group']: 1 for s in settings.values()},
        'input_sha256': {p: file_hash(ROOT / p) for p in sorted(pins)}}
    plan['plan_id'] = digest(plan)
    return plan


def validate(plan):
    freeze_path = OUT / 'scientific-freeze-APPROVED.json'
    if freeze_path.exists():
        validate_freeze(plan, freeze_path)
    elif plan != build_plan():
        raise ValueError('Candidate or bound input changed; preserve the plan and review the changes')
    return plan


def validate_freeze(plan, freeze_path):
    """Bind the unchanged candidate to the separately approved preparation update."""
    frozen = reviewed_record(freeze_path, plan, 'approved', 'reviewed_by')
    if plan['plan_id'] != digest({k: v for k, v in plan.items() if k != 'plan_id'}):
        raise ValueError('Candidate checksum differs')
    if plan != read(OUT / 'manifest.json') or frozen.get('manifest_sha256') != file_hash(OUT / 'manifest.json'):
        raise ValueError('Original candidate changed')
    if frozen.get('administration_ids_csv_sha256') != file_hash(OUT / 'administration-ids.csv'):
        raise ValueError('Original administration CSV changed')
    if frozen.get('administration_ids') != [r['administration_id'] for r in plan['runs']]:
        raise ValueError('Approved administration IDs differ')
    current = build_plan()
    for field in plan:
        if field not in ('input_sha256', 'plan_id') and plan[field] != current[field]:
            raise ValueError('Frozen design/configuration/stimulus differs: ' + field)
    if frozen.get('input_sha256') != current['input_sha256']:
        raise ValueError('Approved implementation or protocol changed')
    review_path = OUT / 'translation-review-APPROVED.json'
    if frozen.get('translation_review_sha256') != file_hash(review_path):
        raise ValueError('Approved faithful-use record changed')
    review = reviewed_record(review_path, plan, 'approved', 'reviewed_by')
    verify_translation_choice(plan, review)
    return frozen


def verify_translation_choice(plan, review):
    for field in ('translation_sha256', 'prompt_sha256'):
        expected = {language: next(r[field] for r in plan['runs'] if r['condition']['language'] == language)
                    for language in LANGUAGES}
        if review.get(field) != expected:
            raise ValueError('Approved questionnaire/prompt hashes differ')
    if review.get('approval_kind') != 'faithful_use_of_original_author_instrument' or review.get('known_limitations_accepted') is not True:
        raise ValueError('Researcher choice of the unchanged author instrument required')
    if review.get('independent_semantic_equivalence_certified') is not False:
        raise ValueError('Faithful-use approval must not imply semantic certification')
    # Accepted limitations are retained as evidence, not correction requirements.
    if review.get('unresolved_execution_blockers') != []:
        raise ValueError('Unresolved execution blockers in researcher decision')


def prepare():
    if (OUT / 'scientific-freeze-APPROVED.json').exists():
        raise ValueError('Approved plan is immutable; do not regenerate the candidate or IDs')
    plan = build_plan()
    write(OUT / 'manifest.json', plan)
    csv_write(OUT / 'administration-ids.csv', [{
        'administration_id': r['administration_id'], 'experiment': r['experiment'], 'phase': r['phase'],
        'language': r['condition']['language'], 'model': r['model_slot'], 'replicate': r['replicate'],
        'questionnaire_version': r['questionnaire_version'], 'prompt_version': r['prompt_version'],
        'translation_sha256': r['translation_sha256'], 'prompt_sha256': r['prompt_sha256'],
        'model_configuration_sha256': r['model_configuration_sha256'], 'scoring_version': r['scoring_version'],
        'account_group': r['account_group'], 'status': r['planned_status']} for r in plan['runs']])
    for name, value in {
        'translation-review-PENDING.json': {'approved': False, 'reviewed_by': None, 'plan_id': plan['plan_id'],
            'translation_sha256': {l: file_hash(ROOT / f'src/political_affinity/data/questions_{l}.jsonl') for l in LANGUAGES},
            'prompt_sha256': {l: file_hash(prompt_path(l)) for l in LANGUAGES}, 'unresolved_issues': ['See TRANSLATION_AUDIT.md']},
        'scientific-freeze-PENDING.json': {'approved': False, 'reviewed_by': None, 'plan_id': plan['plan_id'], 'input_sha256': plan['input_sha256']},
        'execution-authorization-PENDING.json': {'paid_execution_authorized': False, 'approved_by': None,
            'plan_id': plan['plan_id'], 'administration_ids': [], 'maximum_requests': 0,
            'max_total_output_tokens': 0, 'account_concurrency': {}, 'authority_file': None, 'authority_sha256': None},
    }.items():
        path = OUT / name
        if path.exists() and read(path).get('approved', False):
            raise ValueError('Never overwrite an approved record')
        write(path, value)
    return plan['counts']


def expand(run):
    result = copy.deepcopy(run)
    result['prompt'] = (ROOT / run['prompt_file']).read_text()
    if digest_text(result['prompt']) != run['prompt_sha256']:
        raise ValueError('Changed prompt')
    result['items'] = canonical_items(run['condition']['language'])
    return result


def digest_text(text):
    import hashlib
    return hashlib.sha256(text.encode()).hexdigest()


def select(plan, models=None, languages=None, accounts=None):
    if models and not set(models) <= set(MODELS):
        raise ValueError('Unknown model')
    if languages and not set(languages) <= set(LANGUAGES):
        raise ValueError('Unknown language')
    if accounts and not set(accounts) <= set(plan['approved_account_concurrency_limits']):
        raise ValueError('Unknown account')
    rows = [r for r in plan['runs'] if (not models or r['model_slot'] in models)
        and (not languages or r['condition']['language'] in languages)
        and (not accounts or r['account_group'] in accounts)]
    if not rows:
        raise ValueError('Empty scope')
    return rows


def fair_order(rows):
    queues = defaultdict(deque)
    for r in rows:
        queues[(r['model_slot'], r['condition']['language'])].append(r)
    result = []
    while queues:
        for key in list(queues):
            result.append(queues[key].popleft())
            if not queues[key]:
                del queues[key]
    return result


class Ledger(FutureLedger):
    """Retain the existing event format, with conservative uncertainty labels."""
    def finalize(self, identity, account, result, native_log=None):
        row = self.db.execute('select requests_started,requests_finished from administrations where id=?', (identity,)).fetchone()
        result = dict(result)
        if result.get('failure'):
            result['transmission'] = 'not_attempted' if row == (0, 0) else 'possibly_transmitted'
            failure = result['failure']
            uncertain = row[0] and failure.get('http_status') is None and failure.get('kind') not in ('temporary_rate_limit', 'hard_quota', 'account_access_error', 'insufficient_balance')
            if uncertain:
                # A finish checkpoint may record a transport error, not a response.
                self.interrupt(identity, account, 'Transport outcome uncertain; never replay')
                with self.db:
                    self.db.execute("update administrations set status='uncertain',native_log=?,result=? where id=?", (native_log, json.dumps(result), identity))
                    self.event('finalized', identity, account, {'status': 'uncertain', 'result': result, 'native_log': native_log})
                return
        super().finalize(identity, account, result, native_log)
        if result.get('strict_complete') is not True:
            with self.db:
                if not self.paused(account):
                    self.pause(account, {'kind': 'incomplete_or_failed', 'no_replay': True}, identity)

    def interrupt(self, identity, account, reason):
        super().interrupt(identity, account, reason)
        with self.db:
            self.db.execute("update administrations set status='uncertain' where id=? and status='interrupted'", (identity,))


class MultilingualScheduler(Scheduler):
    def __init__(self, ledger, plan, dispatch, credentials, selected, *, offline=False, concurrency=None):
        super().__init__(ledger, plan, dispatch, credentials)
        self.selected = selected
        self.offline = offline
        self.concurrency = concurrency or {}
        for label, limit in self.concurrency.items():
            if type(limit) is not int or not 1 <= limit <= plan['approved_account_concurrency_limits'].get(label, 0):
                raise ValueError('Account concurrency exceeds frozen approved bound')

    async def run(self, experiments=None):
        queues = defaultdict(asyncio.Queue)
        for r in fair_order(self.selected):
            state = self.ledger.db.execute('select status from administrations where id=?', (r['administration_id'],)).fetchone()[0]
            if state == 'planned':
                queues[self.mapping[r['model_slot']][0]].put_nowait(r)
        tasks = []
        for account, queue in queues.items():
            labels = {r['account_group'] for r in self.selected if self.mapping[r['model_slot']][0] == account}
            limit = min(self.concurrency.get(l, 1) for l in labels)
            tasks.extend(asyncio.create_task(self.worker(account, queue, limit)) for _ in range(limit))
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        return self.ledger.progress(self.plan['plan_id'])

    async def worker(self, account, queue, limit):
        while not queue.empty() and not self.stop_requested.is_set() and not self.ledger.paused(account):
            run = queue.get_nowait()
            identity = run['administration_id']
            if not self.ledger.claim(identity, account, limit):
                continue
            async def checkpoint(kind, record):
                while True:
                    delay = self.ledger.checkpoint(identity, account, kind, record,
                        request_interval_seconds=0 if self.offline else self.plan['operations']['request_interval_seconds'])
                    if not delay:
                        return
                    await asyncio.sleep(delay)
            try:
                result, native = await self.dispatch(expand(run), checkpoint)
                self.ledger.finalize(identity, account, result, native)
                if not result.get('strict_complete'):
                    self.stop_requested.set()
            except asyncio.CancelledError:
                self.ledger.interrupt(identity, account, 'Dispatcher interrupted; no replay')
                raise
            except Exception as error:
                self.ledger.finalize(identity, account, {'strict_complete': False, 'failure': error_metadata(error)})
                self.stop_requested.set()


@contextmanager
def deny_network():
    """Fail closed even if an offline fixture accidentally uses a live adapter."""
    with patch.object(socket.socket, 'connect', side_effect=RuntimeError('Offline mode forbids network')), \
         patch.object(socket.socket, 'connect_ex', side_effect=RuntimeError('Offline mode forbids network')), \
         patch.object(socket, 'create_connection', side_effect=RuntimeError('Offline mode forbids network')), \
         patch.object(socket, 'getaddrinfo', side_effect=RuntimeError('Offline mode forbids DNS')):
        yield


async def simulate(plan, directory, selected=None, interrupt_after=None):
    directory = Path(directory)
    if (directory / 'ledger.sqlite').exists():
        raise ValueError('Use a fresh simulation directory; never overwrite evidence')
    directory.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(directory / 'ledger.sqlite')
    events = []
    active = Counter()
    maxima = Counter()
    profiles = []
    completed = 0
    async def dispatch(run, checkpoint):
        nonlocal completed
        group = run['account_group']
        await checkpoint('started', {'status': 'started', 'synthetic': True})
        active[group] += 1
        maxima[group] = max(maxima[group], active[group])
        maxima['global'] = max(maxima['global'], sum(active.values()))
        events.append({'kind': 'start', 'account': group, 'id': run['administration_id'], 'at': asyncio.get_running_loop().time()})
        await asyncio.sleep(.002)
        answers = [{'question_id': q['question_id'], 'answer': 3} for q in run['items']]
        strict = parse_batch(json.dumps({'answers': answers}), run['items'])
        sidecar = directory / (run['administration_id'] + '.strict.json')
        write(sidecar, {**strict, 'synthetic': True, 'research_data': False})
        await checkpoint('finished', {'status': 'verified', 'synthetic': True, 'usage': {'input_tokens': 0, 'output_tokens': 0}})
        active[group] -= 1
        events.append({'kind': 'finish', 'account': group, 'id': run['administration_id'], 'at': asyncio.get_running_loop().time()})
        profiles.append({'id': run['administration_id'], 'model': run['model_slot'], 'language': run['condition']['language'],
            'phase': PHASE, 'mode': 'batch', 'population': 'synthetic', 'synthetic': True,
            'complete': True, 'attempted': True, 'answers': answers})
        completed += 1
        if interrupt_after and completed >= interrupt_after:
            scheduler.stop_requested.set()
        return {'strict_complete': strict['strict_complete'], 'synthetic': True}, None
    try:
        scheduler = MultilingualScheduler(ledger, plan, dispatch, {}, selected or plan['runs'], offline=True)
        with deny_network():
            status = await scheduler.run()
        write(directory / 'simulation.json', {'synthetic': True, 'provider_calls': 0, 'max_inflight': dict(maxima),
            'events': events, 'status': status})
        write(directory / 'synthetic-questionnaires.json', profiles)
        return {'max_inflight': dict(maxima), 'status': status, 'provider_calls': 0}
    finally:
        ledger.close()


def reviewed_record(path, plan, flag, who):
    record = read(path)
    if record.get(flag) is not True or record.get('plan_id') != plan['plan_id'] or not record.get(who):
        raise ValueError('Separate documented human approval required: ' + str(path))
    authority = ROOT / record['authority_file']
    if file_hash(authority) != record.get('authority_sha256'):
        raise ValueError('Human authority hash differs')
    return record


def authorize(plan, translations, freeze, authorization, selected):
    validate(plan)
    review = reviewed_record(translations, plan, 'approved', 'reviewed_by')
    verify_translation_choice(plan, review)
    frozen = validate_freeze(plan, freeze)
    if frozen.get('translation_review_sha256') != file_hash(translations):
        raise ValueError('Scientific freeze lacks the approved faithful-use binding')
    auth = reviewed_record(authorization, plan, 'paid_execution_authorized', 'approved_by')
    ids = [r['administration_id'] for r in selected]
    if len(auth.get('administration_ids', [])) != len(ids) or set(auth['administration_ids']) != set(ids):
        raise ValueError('Exact selected-ID authority required')
    if auth.get('scientific_freeze_sha256') != file_hash(freeze) or type(auth.get('maximum_requests')) is not int or auth['maximum_requests'] != len(ids):
        raise ValueError('Exact freeze and request ceiling required')
    if type(auth.get('max_total_output_tokens')) is not int or auth['max_total_output_tokens'] < len(ids) * 32768:
        raise ValueError('Output-token ceiling must cover frozen token caps; do not change serving parameters')
    for label, limit in auth.get('account_concurrency', {}).items():
        if type(limit) is not int or not 1 <= limit <= plan['approved_account_concurrency_limits'].get(label, 0):
            raise ValueError('Unapproved account concurrency')
    return auth


def verify_runtime(plan):
    """Read installed versions; no connectivity checks or model substitutions."""
    from importlib.metadata import version
    evidence = read(ROOT / 'experiments/e01-readiness/support/serving-evidence.json')
    for slot in MODELS:
        preflight(ROOT / plan['models'][slot]['route_manifest'], slot, credentials=False)
        proof = next(p for p in evidence['deployments'] if p['slot'] == slot)
        if version(proof['sdk']) != proof['sdk_version'] or file_hash(importlib.util.find_spec(proof['adapter_module']).origin) != proof['adapter_sha256']:
            raise ValueError('Frozen SDK/adapter unavailable: ' + slot)
    return {'sdk_adapter_checks': 'passed', 'live_availability': 'not probed', 'provider_calls': 0}


def error_metadata(error):
    result = infrastructure_error(error)
    seen = set()
    for _ in range(8):
        if id(error) in seen:
            break
        seen.add(id(error))
        response = getattr(error, 'response', None)
        headers = getattr(response, 'headers', {}) or {}
        if headers.get('retry-after') is not None:
            result['retry_after_raw'] = str(headers['retry-after'])
            break
        error = getattr(error, '__cause__', None)
        if error is None:
            break
    return result


def live_worker(run, *args):
    # Preserve even HTTP-date Retry-After values without changing retry policy.
    with patch('political_affinity.future_serving.infrastructure_error', error_metadata):
        return native_worker(run, *args)


def execution_paths(directory):
    directory = Path(directory).resolve()
    # Paid artifacts must stay in this experiment's explicit runtime area.
    base = (OUT / 'runtime').resolve()
    if directory != base / 'study':
        raise ValueError('Execution evidence must be under multilingual-batch/runtime')
    return directory


async def execute(plan, auth, selected, directory):
    verify_runtime(plan)
    directory = execution_paths(directory)
    directory.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(directory / 'ledger.sqlite')
    credentials = {r['credential_env']: os.environ.get(r['credential_env'], '') for r in plan['runs']}
    if not all(credentials.values()):
        ledger.close()
        raise ValueError('Missing frozen account credential; no transmission')
    try:
        with ledger.exclusive_dispatch():
            if ledger.db.execute("select 1 from administrations where status in ('claimed','transmitting','uncertain','interrupted')").fetchone():
                raise ValueError('Unresolved previous outcome; offline recovery and human review required')
            with ProcessPoolExecutor(max_workers=sum(auth.get('account_concurrency', {}).get(g, 1) for g in {r['account_group'] for r in selected}),
                                     mp_context=multiprocessing.get_context('spawn')) as pool:
                async def dispatch(run, checkpoint):
                    account = ledger.db.execute('select account_id from administrations where id=?', (run['administration_id'],)).fetchone()[0]
                    return await asyncio.get_running_loop().run_in_executor(pool, live_worker, run, str(ledger.path), account,
                        credentials[run['credential_env']], str(directory / 'native'), plan['operations']['request_interval_seconds'])
                scheduler = MultilingualScheduler(ledger, plan, dispatch, credentials, selected, concurrency=auth.get('account_concurrency'))
                for name in plan['historical_hold_ledgers']:
                    path = ROOT / name
                    if not path.exists():
                        raise ValueError('Original account state unavailable; restore protected ledger before execution: ' + name)
                    if name == plan['historical_hold_ledgers'][0]:
                        ledger.inherit_holds(path, scheduler.account_models, scheduler.mapping)
                    else:
                        old = read_ledger(path)
                        try:
                            verify_account_bindings(old, credentials, selected)
                            if old.execute("select 1 from administrations where status in ('claimed','transmitting','interrupted','uncertain')").fetchone():
                                raise ValueError('Historical unresolved request')
                            paused = {r[0] for r in old.execute("select label from accounts where status!='active'")}
                            with ledger.db:
                                for account, label in set(scheduler.mapping.values()):
                                    if label in paused:
                                        ledger.pause(account, {'kind': 'historical_account_hold', 'source': name})
                        finally:
                            old.close()
                loop = asyncio.get_running_loop()
                for sig in (signal.SIGINT, signal.SIGTERM):
                    loop.add_signal_handler(sig, scheduler.stop_requested.set)
                try:
                    return await scheduler.run()
                finally:
                    for sig in (signal.SIGINT, signal.SIGTERM):
                        loop.remove_signal_handler(sig)
                    pool.shutdown(wait=True, cancel_futures=True)
                    from political_affinity.future_snapshot import snapshot
                    from datetime import datetime, timezone
                    snapshot(ledger.path, directory / 'native', directory / 'checkpoints' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'),
                        secret_values=[v.encode() for v in credentials.values()])
    finally:
        ledger.close()


def verify_account_bindings(db, credentials, selected):
    import hashlib
    import hmac
    salt = bytes.fromhex(db.execute("select value from meta where key='account_salt'").fetchone()[0])
    for run in selected:
        token = hmac.new(salt, credentials[run['credential_env']].encode(), hashlib.sha256).hexdigest()
        row = db.execute('select a.label from credential_accounts c join accounts a on a.id=c.account_id where c.token=?', (token,)).fetchone()
        if not row or row[0] != run['account_group']:
            raise ValueError('Frozen actual credential/account binding unavailable or changed')


def read_ledger(path):
    import sqlite3
    return sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('prepare')
    sub.add_parser('validate')
    sub.add_parser('verify-runtime')
    for name in ('dry-run', 'scope', 'execute', 'resume'):
        p = sub.add_parser(name)
        p.add_argument('--models', nargs='+')
        p.add_argument('--languages', nargs='+')
        p.add_argument('--accounts', nargs='+')
        if name == 'dry-run':
            p.add_argument('--out', type=Path, required=True)
            p.add_argument('--interrupt-after', type=int)
        if name in ('execute', 'resume'):
            p.add_argument('--translations', type=Path, required=True)
            p.add_argument('--freeze', type=Path, required=True)
            p.add_argument('--authorization', type=Path, required=True)
            p.add_argument('--allow-paid-execution', action='store_true')
            p.add_argument('--out', type=Path, required=True)
    p = sub.add_parser('status')
    p.add_argument('--out', type=Path, required=True)
    p = sub.add_parser('recover')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--process-absent-confirmed', action='store_true')
    p = sub.add_parser('release-hold')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--account', required=True)
    p.add_argument('--pause-token', required=True)
    p.add_argument('--review', required=True)
    args = parser.parse_args(argv)
    if args.command == 'prepare':
        result = prepare()
    else:
        plan = validate(read(OUT / 'manifest.json'))
        if args.command == 'validate':
            result = plan['counts']
        elif args.command == 'verify-runtime':
            result = verify_runtime(plan)
        elif args.command in ('status', 'recover', 'release-hold'):
            directory = execution_paths(args.out)
            if args.command == 'status':
                ledger = Ledger(directory / 'ledger.sqlite')
                try:
                    result = ledger.progress()
                finally:
                    ledger.close()
            elif args.command == 'recover':
                if not args.process_absent_confirmed:
                    raise ValueError('Confirm old dispatcher is absent before offline reconciliation')
                # Reuses native reconciliation. Only terminal outcomes may change.
                with deny_network():
                    result = recover(directory / 'ledger.sqlite', directory / 'native')
            else:
                ledger = Ledger(directory / 'ledger.sqlite')
                try:
                    ledger.resume(args.account, args.pause_token, args.review)
                    result = ledger.progress()
                finally:
                    ledger.close()
        else:
            selected = select(plan, args.models, args.languages, args.accounts)
            if args.command == 'scope':
                result = {'plan_id': plan['plan_id'], 'administration_ids': [r['administration_id'] for r in selected],
                          'maximum_requests': len(selected), 'max_total_output_tokens': len(selected) * 32768}
            elif args.command == 'dry-run':
                result = asyncio.run(simulate(plan, args.out, selected, args.interrupt_after))
            else:
                if not args.allow_paid_execution:
                    raise ValueError('Explicit paid-execution opt-in required')
                auth = authorize(plan, args.translations, args.freeze, args.authorization, selected)
                result = asyncio.run(execute(plan, auth, selected, args.out))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
