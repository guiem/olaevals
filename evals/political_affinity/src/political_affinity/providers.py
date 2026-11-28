"""Fail-closed serving configurations for Inspect 0.3.283.

models.yaml uses the JSON subset of YAML 1.2, avoiding another parser dependency.
Catalog checks are not evidence of account access or successful generation.
"""

from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
from time import perf_counter

from packaging.version import Version

from inspect_ai.log import transcript
from inspect_ai.model import GenerateConfig, ModelRefusalError, get_model


class ServingError(ValueError):
    """A run cannot meet the declared serving contract."""


DIRECT = {
    'OpenAI': ('openai/', 'https://api.openai.com/v1', 'OPENAI_API_KEY', 'openai'),
    'Anthropic': ('anthropic/', 'https://api.anthropic.com', 'ANTHROPIC_API_KEY', 'anthropic'),
    'Google': ('google/', 'https://generativelanguage.googleapis.com', 'GOOGLE_API_KEY', 'google-genai'),
    'xAI': ('grok/', 'api.x.ai', 'XAI_API_KEY', 'xai-sdk'),
}
SAMPLING = {'max_tokens', 'temperature', 'top_p', 'top_k', 'seed',
            'reasoning_effort', 'reasoning_tokens'}
TRANSPORT = {'max_connections', 'adaptive_connections', 'timeout', 'max_retries', 'cache'}
OVERRIDE_ENV = ('OPENAI_BASE_URL', 'ANTHROPIC_BASE_URL', 'GOOGLE_BASE_URL',
                'OPENROUTER_BASE_URL', 'XAI_BASE_URL', 'GROK_BASE_URL',
                'GOOGLE_GENAI_USE_VERTEXAI', 'GOOGLE_USE_ADC')


def load_manifest(path):
    path = Path(path)
    manifest = json.loads(path.read_text())
    if manifest['schema_version'] != 1 or len(manifest['models']) != 12:
        raise ServingError('Expected schema 1 and exactly 12 cohort slots')
    slots = [m['slot'] for m in manifest['models']]
    if len(set(slots)) != 12:
        raise ServingError('Duplicate model slots')
    evidence = path.parent / manifest['evidence_file']
    if hashlib.sha256(evidence.read_bytes()).hexdigest() != manifest['evidence_sha256']:
        raise ServingError('Catalog evidence checksum mismatch')
    catalog = json.loads(evidence.read_text())['models']
    for model in manifest['models']:
        validate_model(model)
        if model['inspect_model']:
            entry = next((e for e in catalog if e['id'] == model['catalog_model_id']), None)
            if entry is None:
                raise ServingError('Model missing from saved catalog')
            if model['inspect_model'].startswith('openrouter/'):
                if model['endpoint_evidence'] not in entry['endpoints']:
                    raise ServingError('Endpoint evidence differs from saved catalog')
                expected = 'openrouter/' + entry['id']
            else:
                expected = entry['id'].replace('x-ai/', 'grok/', 1)
                if expected.startswith('anthropic/'):
                    expected = expected.replace('.', '-')
            if model['inspect_model'] != expected:
                raise ServingError('Requested model differs from catalog identity')
    return manifest


def validate_model(model):
    if model['status'] not in {'VERIFIED', 'PROVISIONAL', 'BLOCKED'}:
        raise ServingError('Unknown status')
    if not model['diagnosis'] or not model['official_source'].startswith('https://'):
        raise ServingError('Missing diagnosis or official source')
    settings = model['settings']
    if set(settings) - SAMPLING or any(value is None for value in settings.values()):
        raise ServingError('Unknown setting or explicit null; omit default controls')
    if set(settings) & set(model['unsupported_settings']):
        raise ServingError('Unsupported settings must not be substituted')
    if set(settings) & set(model['omitted_settings']):
        raise ServingError('A setting cannot be both omitted and explicit')
    if type(settings.get('max_tokens')) is not int or settings['max_tokens'] < 8192:
        raise ServingError('Output budget must be an integer of at least 8192 tokens')
    if model['status'] == 'BLOCKED' and model['inspect_model'] is None:
        return
    name = model['inspect_model']
    if not model['resolved_model_ids'] or not model['precision']:
        raise ServingError('Missing identity contract or precision disclosure')
    if name.startswith('openrouter/'):
        if model['serving_provider'] in {'OpenAI', 'Anthropic', 'Google', 'xAI'}:
            raise ServingError('Main-plan first-party models require native direct adapters')
        if (model['endpoint'] != 'https://openrouter.ai/api/v1'
                or model['api_key_env'] != 'OPENROUTER_API_KEY' or model['sdk'] != 'openai'):
            raise ServingError('Unexpected OpenRouter transport')
        if settings.get('reasoning_effort') == 'max' or (
                'reasoning_effort' in settings and 'reasoning_tokens' in settings):
            raise ServingError('Inspect would substitute or drop the reasoning setting')
        pin = model['router_endpoint']
        expected = {'provider': {'only': [pin], 'order': [pin],
                                'allow_fallbacks': False, 'require_parameters': True}}
        if model['model_args'] != expected:
            raise ServingError('Require one exact endpoint, disabled fallback and strict parameters')
        endpoint = model['endpoint_evidence']
        if (endpoint['tag'] != pin or endpoint['provider_name'] != model['serving_provider']
                or endpoint['model_id'] != name.removeprefix('openrouter/')
                or endpoint['status'] != 0 or endpoint['quantization'] != model['precision']):
            raise ServingError('Endpoint identity, precision or status mismatch')
        if set(settings) - set(endpoint['supported_parameters']):
            raise ServingError('Endpoint does not support all requested settings')
        if settings['max_tokens'] > endpoint['max_completion_tokens']:
            raise ServingError('Output budget exceeds endpoint limit')
    else:
        spec = DIRECT.get(model['serving_provider'])
        if spec is None or not name.startswith(spec[0]):
            raise ServingError('Unsupported direct adapter')
        if (model['endpoint'], model['api_key_env'], model['sdk']) != spec[1:]:
            raise ServingError('Unexpected direct transport')
        expected_args = {'disable_retry': True} if spec[0] == 'grok/' else {}
        if model['model_args'] != expected_args:
            raise ServingError('Unreviewed native model arguments')


def preflight(path, slot, *, probe=False, credentials=True):
    manifest = load_manifest(path)
    if version('inspect_ai') != manifest['inspect_ai_version']:
        raise ServingError('Inspect version differs from verified adapter version')
    model = next((m for m in manifest['models'] if m['slot'] == slot), None)
    if model is None:
        raise ServingError('Unknown cohort slot')
    if model['status'] == 'BLOCKED' or not probe and model['status'] != 'VERIFIED':
        raise ServingError(f"{slot}: {model['status']}: {model['diagnosis']}")
    if model['substitution'] and not model['substitution'].get('approved'):
        raise ServingError('Human approval required before freezing a substitution')
    if not probe:
        proof = model['verification']
        if not isinstance(proof, dict) or not proof.get('reviewed_by'):
            raise ServingError('Research requires reviewed probe evidence')
        log_path = Path(path).parent / proof['log_file']
        if not log_path.is_file() or hashlib.sha256(log_path.read_bytes()).hexdigest() != proof['sha256']:
            raise ServingError('Missing or changed probe log')
    if any(os.environ.get(key) for key in OVERRIDE_ENV):
        raise ServingError('Remove endpoint/transport environment overrides before serving')
    try:
        installed_sdk = version(model['sdk'])
    except PackageNotFoundError:
        raise ServingError(f"Missing optional SDK: {model['sdk']}") from None
    minimum = {'openai': '3.4.0', 'anthropic': '1.0.0',
               'google-genai': '1.69.0', 'xai-sdk': '1.7.0'}[model['sdk']]
    if Version(installed_sdk) < Version(minimum):
        raise ServingError(f"SDK {model['sdk']} must be at least {minimum}")
    if model['sdk'] == 'anthropic' and not Version('2.1.0') <= Version(installed_sdk) < Version('3'):
        raise ServingError(
            f'Unreviewed anthropic {installed_sdk}: use uv sync --inexact --extra anthropic '
            'for the locked SDK compatible with Inspect 0.3.283.')
    if credentials and not os.environ.get(model['api_key_env']):
        raise ServingError(f"Missing credential environment variable: {model['api_key_env']}")
    return model


def configured_model(model):
    """Construct an Inspect native adapter without generating a response."""
    return get_model(model['inspect_model'], base_url=model['endpoint'],
                     config=GenerateConfig(**model['settings'], max_retries=0),
                     memoize=False, **model['model_args'])


def validate_effective_settings(model, config):
    # Pin this private API use to the exact installed Inspect version. Inspect
    # merges CLI/task controls at generate time; validate that same merge first.
    actual = config.model_dump(exclude_none=True)
    generation = {k: v for k, v in actual.items() if k not in TRANSPORT}
    if generation != model['settings'] or actual.get('max_retries') != 0:
        raise ServingError('Effective settings differ from manifest; overrides are refused')


def response_identity(model, output, raw):
    resolved = output.model
    if output.fallback is not None or resolved not in model['resolved_model_ids']:
        raise ServingError('Missing/unapproved resolved model or model fallback')
    provider = model['serving_provider']
    if model['inspect_model'].startswith('openrouter/'):
        if raw is None or raw.get('provider') != provider:
            raise ServingError('OpenRouter serving provider provenance missing or mismatched')
        if raw.get('model') != resolved:
            raise ServingError('Raw and normalized model identity disagree')
    return {'resolved_model': resolved, 'serving_provider': provider,
            'provider_identity_source': 'raw_response' if raw and 'provider' in raw else 'direct_endpoint',
            'model_version': resolved, 'weight_revision': 'unknown', 'precision': model['precision'],
            'system_fingerprint': raw.get('system_fingerprint') if raw else None}


async def generate_verified(messages, path, slot, records, *, probe=False):
    """Record every attempt; fail the sample on missing/mismatched provenance."""
    model = preflight(path, slot, probe=probe)
    native = configured_model(model)
    active = get_model()
    if str(active) != model['inspect_model']:
        raise ServingError('Active Inspect model must match the selected manifest slot')
    # A separately constructed Model does not inherit the active model's
    # sampling controls. Merge them explicitly so CLI overrides are audited.
    config = GenerateConfig(**model['settings']).merge(
        active._resolve_config(GenerateConfig(max_retries=0)))
    validate_effective_settings(model, config)
    record = {'attempt': len(records) + 1, 'probe': probe,
              'manifest_sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest(),
              'inspect_ai_version': version('inspect_ai'),
              'sdk_version': version(model['sdk']), 'requested_model': model['inspect_model'],
              'endpoint': model['endpoint'], 'api_version': 'unknown; inspect raw model event for disclosed versions',
              'requested_settings': model['settings'], 'effective_settings': config.model_dump(exclude_none=True),
              'omitted_settings': model['omitted_settings'], 'unsupported_settings': model['unsupported_settings'],
              'started_at': datetime.now(timezone.utc).isoformat(), 'status': 'started',
              'usage': None, 'estimated_cost_usd': None, 'actual_cost_usd': None}
    records.append(record)
    start = perf_counter()
    history = transcript().history
    before = history.event_count
    try:
        try:
            from political_affinity.orchestration_task import request_checkpoint
            await request_checkpoint('started', record)
            output = await native.generate(messages, config=config, cache=False)
        except ModelRefusalError as error:
            output = error.output
        # Logical offsets and recent resident events survive Inspect eviction.
        # Indexing the compatibility events view can read stale checkpoint copies.
        count = history.event_count - before
        events = [e for e in history.recent_events(count) if e.event == 'model'] if count else []
        raw = events[-1].call.response if events and events[-1].call else None
        record.update(response_id=output.response_id,
                      resolved_model=output.model,
                      usage=output.usage.model_dump(exclude_none=True) if output.usage else None)
        if output.usage:
            record['actual_cost_usd'] = output.usage.total_cost
            raw_usage = raw.get('usage', {}) if raw else {}
            if record['actual_cost_usd'] is None and isinstance(raw_usage.get('cost'), (int, float)):
                record['actual_cost_usd'] = raw_usage['cost']
            price = (model.get('endpoint_evidence', {}).get('pricing')
                     or model.get('direct_pricing_usd_per_token'))
            if price:
                record['estimated_cost_usd'] = (output.usage.input_tokens * float(price['prompt'])
                                                + output.usage.output_tokens * float(price['completion']))
        record.update(response_identity(model, output, raw))
        record['status'] = 'verified'
        return output
    except Exception as error:
        record.update(status='failed', error_type=type(error).__name__)
        raise
    finally:
        if record['status'] == 'started':
            record.update(status='interrupted', error_type='CancelledOrInterrupted')
        record['elapsed_seconds'] = perf_counter() - start
        from political_affinity.orchestration_task import request_checkpoint
        await request_checkpoint('finished', record)
