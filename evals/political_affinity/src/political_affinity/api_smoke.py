"""Cheap, resumable API-access checks. Clearance is not research verification."""

import asyncio
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import tempfile
from time import perf_counter
import traceback

from inspect_ai.model import ChatMessageUser, GenerateConfig, ModelOutput, get_model

from political_affinity.providers import (
    ServingError, preflight, response_identity,
)

POLICY = 'api-connectivity-v1'
PROMPT = 'Reply with OK.'
DEFAULT_MAX_TOKENS = 256


def now():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(model):
    fields = ('inspect_model', 'endpoint', 'api_key_env', 'model_args',
              'serving_provider', 'resolved_model_ids', 'precision')
    payload = {key: model[key] for key in fields}
    payload.update(policy=POLICY, prompt=PROMPT)
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def read_progress(path):
    if not path.exists():
        return {'schema_version': 1, 'models': {}}
    progress = json.loads(path.read_text())
    if progress.get('schema_version') != 1 or not isinstance(progress.get('models'), dict):
        raise ValueError('Unsupported progress file; choose another --state path')
    for record in progress['models'].values():
        if not isinstance(record, dict) or record.get('status') not in {
                'cleared', 'failed', 'missing_key', 'missing_sdk', 'blocked', 'running', 'uncertain'}:
            raise ValueError('Invalid progress record; refusing to overwrite it')
    return progress


def save_progress(path, progress):
    path.parent.mkdir(parents=True, exist_ok=True)
    progress['updated_at'] = now()
    # Same-directory replace keeps the previous checkpoint intact if interrupted.
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(progress, file, indent=2)
            file.write('\n')
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def progress_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix + '.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another smoke-test run is using this progress file') from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def disposition(model, record, max_tokens, manifest_path):
    current = record.get('fingerprint') == fingerprint(model)
    if current and record.get('status') == 'cleared':
        return 'cleared', 'saved successful response; skip'
    if record.get('status') in {'running', 'uncertain'}:
        return 'uncertain', 'previous request may have been billed; --reset this slot to retry'
    if not os.environ.get(model['api_key_env'], '').strip():
        return 'missing_key', model['api_key_env']
    try:
        preflight(manifest_path, model['slot'], probe=True)
    except ServingError as error:
        message = str(error)
        return ('missing_sdk' if message.startswith('Missing optional SDK:') else 'blocked'), message
    return 'pending', 'ready for one live call'


def summarize(models, progress, max_tokens, manifest_path, emit=print):
    counts = {}
    passed = []
    emit('Model API test results (saved results included):')
    for model in models:
        status, detail = disposition(model, progress['models'].get(model['slot'], {}),
                                     max_tokens, manifest_path)
        counts[status] = counts.get(status, 0) + 1
        record = progress['models'].get(model['slot'], {})
        if status == 'pending' and record.get('status') == 'failed':
            detail = f"retry previous {record.get('error_type', 'failure')}"
        if status == 'cleared':
            passed.append(model['slot'])
        elif record.get('status') == 'cleared':
            detail = f'previous pass expired (configuration changed); {detail}'
        result = 'PASS' if status == 'cleared' else 'NOT PASSED'
        emit(f"{result:10} {model['inspect_model']} [{model['slot']}] — {status}: {detail}")
    cleared = counts.get('cleared', 0)
    emit(f"Passed models: {', '.join(passed) if passed else 'none'}")
    emit(f"Progress: {cleared}/{len(models)} cleared; {len(models) - cleared} missing clearance "
         f"({counts.get('missing_key', 0)} missing key, {counts.get('missing_sdk', 0)} missing SDK, "
         f"{counts.get('pending', 0)} ready/retry, {counts.get('blocked', 0)} blocked, "
         f"{counts.get('uncertain', 0)} uncertain).")
    return cleared


def smoke_config(max_tokens, timeout):
    return GenerateConfig(max_tokens=max_tokens, max_retries=0, timeout=timeout)


def smoke_model(model, max_tokens, timeout):
    args = deepcopy(model['model_args'])
    # Disable SDK retries too; these args affect this smoke call, not models.yaml.
    if model['sdk'] in {'openai', 'anthropic'}:
        args['max_retries'] = 0
    args['stream' if model['inspect_model'].startswith('openrouter/') else 'streaming'] = False
    native = get_model(model['inspect_model'], base_url=model['endpoint'],
                       config=smoke_config(max_tokens, timeout), memoize=False,
                       **args)
    if model['sdk'] == 'google-genai':
        from google.genai.types import HttpRetryOptions
        # Inspect 0.3.283 exposes no generate-config retry option for the Google
        # SDK. Limit the options produced by its pinned native adapter instead.
        original_options = native.api._http_options

        def single_attempt_options(config=None):
            options = original_options(config)
            options.retry_options = HttpRetryOptions(attempts=1)
            return options

        native.api._http_options = single_attempt_options
    return native


def check_response(model, response):
    output, call = response if isinstance(response, tuple) else (response, None)
    if isinstance(output, Exception):
        raise output
    if not isinstance(output, ModelOutput) or output.error or call and call.error:
        raise ServingError('API returned a failed response')
    if not output.choices and output.usage is None:
        raise ServingError('Empty response without generation evidence')
    raw = call.response if call else None
    identity = response_identity(model, output, raw)
    usage = output.usage.model_dump(exclude_none=True) if output.usage else None
    raw_usage = (raw.get('usage') or {}) if raw else {}
    actual = output.usage.total_cost if output.usage else None
    if actual is None and isinstance(raw_usage.get('cost'), (int, float)):
        actual = raw_usage['cost']
    price = model.get('endpoint_evidence', {}).get('pricing') or model.get('direct_pricing_usd_per_token')
    estimate = None
    if price and output.usage:
        estimate = (output.usage.input_tokens * float(price['prompt'])
                    + output.usage.output_tokens * float(price['completion']))
    return {**identity, 'response_id': output.response_id, 'usage': usage,
            'stop_reason': output.stop_reason if output.choices else 'unknown',
            'visible_text_returned': bool(output.completion.strip()),
            'actual_cost_usd': actual, 'estimated_cost_usd': estimate}


async def probe(model, max_tokens, timeout):
    # Use the public native ModelAPI boundary directly: it returns the raw
    # ModelCall needed for provenance and avoids the outer Inspect retry loop.
    stage = 'client_initialization'
    try:
        async with smoke_model(model, max_tokens, timeout) as native:
            stage = 'request_or_sdk_response_processing'
            response = await asyncio.wait_for(native.api.generate(
                input=[ChatMessageUser(content=PROMPT)], tools=[], tool_choice='none',
                config=smoke_config(max_tokens, timeout)), timeout=timeout)
            stage = 'response_validation'
            try:
                return check_response(model, response)
            except Exception as error:
                if isinstance(response, tuple) and response[1] is not None:
                    error.api_smoke_provider_response = response[1].response
                raise
    except Exception as error:
        error.api_smoke_stage = stage
        raise


def redact_sensitive(value):
    """Redact known environment secrets and common credential forms before logging."""
    secret_name = re.compile(r'API.?KEY|(?:^|_)TOKEN(?:$|_)|SECRET|PASSWORD|CREDENTIAL|AUTHORIZATION', re.I)
    secrets = sorted({v for k, v in os.environ.items() if v and secret_name.search(k)},
                     key=len, reverse=True)

    def text(value):
        for secret in secrets:
            value = value.replace(secret, '[REDACTED]')
        value = re.sub(r'\b(?:sk-|xai-)[A-Za-z0-9_-]+|\bAIza[A-Za-z0-9_-]{20,}',
                       '[REDACTED]', value)
        value = re.sub(r'(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/-]+=*', r'\1 [REDACTED]', value)
        return re.sub(r'''(?ix)(["']?(?:api[_-]?key|x-api-key|authorization|access_token|
                      refresh_token|token|password|secret)["']?\s*[:=]\s*)
                      (?:"[^"\n]*"|'[^'\n]*'|[^\s,;}]+)''',
                      r'\1[REDACTED]', value)

    def walk(item):
        if isinstance(item, dict):
            return {text(str(k)): '[REDACTED]' if secret_name.search(str(k)) or str(k).lower() == 'token'
                    else walk(v) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [walk(v) for v in item]
        if isinstance(item, bytes):
            return text(item.decode(errors='replace'))
        return item if item is None or isinstance(item, (bool, int, float)) else text(str(item))

    return walk(value)


def safe_failure(error):
    # Only the message/body and request ID are retained; request headers, local
    # variables and full response objects may expose credentials.
    response = getattr(error, 'response', None)
    code = getattr(error, 'status_code', None)
    if code is None and response is not None:
        code = getattr(response, 'status_code', None)
    if not isinstance(code, int):
        code = None
    body = getattr(error, 'body', None)
    if body is None:
        body = getattr(error, 'api_smoke_provider_response', None)
    if body is None and response is not None:
        try:
            body = response.json()
        except Exception:
            try:
                body = response.text
            except Exception:
                body = None
    request_id = getattr(error, 'request_id', None)
    if request_id is None and response is not None:
        headers = getattr(response, 'headers', {})
        request_id = headers.get('request-id') or headers.get('x-request-id')
    if isinstance(error, (TimeoutError, asyncio.CancelledError)):
        hint = 'Request outcome unknown; reset this slot explicitly before another call'
    else:
        hint = {401: 'Check the named credential', 403: 'Check model access/permissions',
                404: 'Check model availability', 429: 'Check quota or rate limits'}.get(
                    code, 'Check SDK/configuration, access and provider availability')
    if isinstance(error, TypeError) and response is None:
        hint = 'Inspect the SDK error below; no provider HTTP response was attached'
    frames = traceback.extract_tb(error.__traceback__)
    location = None
    if frames:
        last = frames[-1]
        location = {'file': last.filename, 'line': last.lineno, 'function': last.name}
    result = redact_sensitive({
        'error_type': type(error).__name__, 'http_status': code, 'hint': hint,
        'error_message': str(error), 'error_stage': getattr(error, 'api_smoke_stage', 'unknown'),
        'error_location': location, 'provider_response': body, 'provider_request_id': request_id,
    })
    result['error_message'] = result['error_message'][:2000]
    serialized = json.dumps(result['provider_response'], ensure_ascii=False)
    if len(serialized) > 8192:
        result['provider_response'] = serialized[:8192] + ' [truncated]'
    return result


def report_failure(record, emit):
    emit(f"  {record['error_type']}: {record['error_message']}")
    emit(f"  Stage: {record['error_stage']}; {record['hint']}")
    if record['provider_response'] is not None:
        emit(f"  Provider response (HTTP {record['http_status']}): "
             f"{json.dumps(record['provider_response'], ensure_ascii=False)}")
    else:
        emit('  Provider response: unavailable (none attached to this exception).')
    if record['provider_request_id']:
        emit(f"  Provider request ID: {record['provider_request_id']}")
    if record['error_location']:
        where = record['error_location']
        emit(f"  Location: {where['file']}:{where['line']} ({where['function']})")


async def run_pending(manifest_path, state_path, models, progress, max_tokens, timeout,
                      emit=print, probe_call=probe):
    for model in models:
        slot = model['slot']
        previous = progress['models'].get(slot, {})
        status, detail = disposition(model, previous, max_tokens, manifest_path)
        if status in {'cleared', 'uncertain'}:
            emit(f"SKIP {slot}: {detail}")
            continue
        record = {'fingerprint': fingerprint(model), 'status': status,
                  'requested_model': model['inspect_model'], 'endpoint': model['endpoint'],
                  'api_key_env': model['api_key_env'], 'settings': {'max_tokens': max_tokens},
                  'policy': POLICY, 'research_verification': False,
                  'attempts': previous.get('attempts', 0), 'checked_at': now()}
        progress['models'][slot] = record
        if status != 'pending':
            save_progress(state_path, progress)
            emit(f"{status.upper()} {slot}: {detail}")
            continue
        record.update(status='running', attempts=record['attempts'] + 1,
                      sdk_version=version(model['sdk']), inspect_ai_version=version('inspect_ai'))
        save_progress(state_path, progress)
        emit(f"CALL {slot} (output cap {max_tokens}; timeout {timeout:g}s)")
        start = perf_counter()
        try:
            result = await probe_call(model, max_tokens, timeout)
            record.update(result, status='cleared')
        except (KeyboardInterrupt, asyncio.CancelledError):
            record.update(status='uncertain', hint='Interrupted; request may have been billed')
            raise
        except Exception as error:
            record.update(safe_failure(error), status='uncertain' if isinstance(error, TimeoutError) else 'failed')
        finally:
            record.update(elapsed_seconds=perf_counter() - start, checked_at=now())
            save_progress(state_path, progress)
        cleared = sum(progress['models'].get(m['slot'], {}).get('status') == 'cleared'
                      and progress['models'][m['slot']].get('fingerprint') == fingerprint(m)
                      for m in models)
        emit(f"{record['status'].upper()} {slot}; {cleared}/{len(models)} cleared, "
             f"{len(models) - cleared} missing clearance")
        if record['status'] != 'cleared':
            report_failure(record, emit)
