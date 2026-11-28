"""Prospective E01 serving: one transport attempt, unchanged generation controls.

The provenance routine is derived from the preserved providers.py implementation.
Historical provider code/logs are not modified or retrospectively relabeled.
"""
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from types import FunctionType, MethodType
from inspect_ai.log import transcript
from inspect_ai.model import GenerateConfig, ModelRefusalError, get_model
from political_affinity.providers import (ServingError, configured_model,
    preflight, response_identity, validate_effective_settings)
from political_affinity.e01_failures import infrastructure_error

TRANSPORT_VERSION='e01-single-transport-attempt-v1'


def billing_usage(model,usage,raw):
    """Keep native usage; xAI protobuf completions exclude reasoning tokens."""
    normalized=dict(usage or {})
    actual=None
    if model['sdk']=='xai-sdk' and raw:
        native=raw.get('usage',{})
        keys=('completionTokens','reasoningTokens','totalTokens','promptTokens')
        if all(type(native.get(k)) is int and native[k]>=0 for k in keys):
            output=native['completionTokens']+native['reasoningTokens']
            if native['totalTokens']==native['promptTokens']+output:
                normalized['output_tokens']=output
            else:
                # Do not settle an internally inconsistent token disclosure.
                normalized['output_tokens']=None
        ticks=native.get('costInUsdTicks')
        if isinstance(ticks,(str,int)) and not isinstance(ticks,bool) and str(ticks).isdigit():
            from decimal import Decimal
            actual=float(Decimal(str(ticks))/Decimal(10**10))
    return normalized,actual


def configured_e01_model(model):
    native=configured_model(model)
    if model['sdk'] in ('openai','anthropic'):
        # Inspect's outer max_retries does not set the SDK client default (2).
        # Each native instance serves one request; no global adapter mutation.
        native.api.client.max_retries=0
        if native.api.client.max_retries!=0:raise ServingError('SDK retries remain enabled')
    elif model['sdk']=='google-genai':
        from google.genai.types import HttpRetryOptions
        original=native.api._http_options
        def single_attempt_options(config=None):
            options=original(config)
            # Explicit attempts=1 also suppresses genai's implicit reconnect
            # replay path. Leaving retry_options=None does not suppress it.
            options.retry_options=HttpRetryOptions(attempts=1)
            return options
        native.api._http_options=single_attempt_options
        # Inspect 0.3.283 also hardcodes a malformed-function regeneration loop,
        # independent of its outer retry setting. Scope its bound to ONE on this
        # instance, preserving the first native response without adding a repair
        # message. No installed source or module-global state is modified.
        original_generate=native.api.generate.__func__
        if 'MAX_TOOL_CALLING_ATTEMPTS' not in original_generate.__globals__:
            raise ServingError('Unreviewed Google adapter retry loop')
        original_globals=original_generate.__globals__
        original_choices=original_globals['completion_choices_from_candidates']
        native.api.e01_adapter_synthetic_text_removed=False
        def content_preserving_choices(model_name,response,computer_use=False):
            choices=original_choices(model_name,response,computer_use)
            candidates=sorted(response.candidates or [],key=lambda candidate:candidate.index or 0)
            for candidate,choice in zip(candidates,choices):
                if candidate.finish_reason==original_globals['FinishReason'].MALFORMED_FUNCTION_CALL:
                    # The generic adapter appends its own apology to model text.
                    # Remove only that known appended block, retaining original
                    # candidate content, signatures and the native raw response.
                    expected=original_globals['malformed_function_apology'](
                        original_globals['_malformed_function_message'](candidate))
                    content=choice.message.content
                    if not isinstance(content,list) or not content or getattr(content[-1],'text',None)!=expected:
                        raise ServingError('Unreviewed Google synthetic response injection')
                    choice.message.content=content[:-1] or ''
                    native.api.e01_adapter_synthetic_text_removed=True
            return choices
        scoped=dict(original_globals,MAX_TOOL_CALLING_ATTEMPTS=1,
                    _malformed_function_retry=lambda response,choice:([],None),
                    completion_choices_from_candidates=content_preserving_choices)
        single_generate=FunctionType(original_generate.__code__,scoped,
            original_generate.__name__,original_generate.__defaults__,original_generate.__closure__)
        single_generate.__kwdefaults__=original_generate.__kwdefaults__
        native.api.generate=MethodType(single_generate,native.api)
    elif model['sdk']=='xai-sdk':
        options=dict(native.api.model_args.get('channel_options',[]))
        if options.get('grpc.enable_retries')!=0 or not native.api.disable_retry:
            raise ServingError('Grok transport retries remain enabled')
    else:raise ServingError('Unreviewed E01 transport SDK')
    return native


async def generate_verified(messages, path, slot, records, *, probe=False):
    """Record every attempt; fail the sample on missing/mismatched provenance."""
    model = preflight(path, slot, probe=probe)
    native = configured_e01_model(model)
    active = get_model()
    if str(active) != model['inspect_model']:
        raise ServingError('Active Inspect model must match the selected manifest slot')
    # A separately constructed Model does not inherit the active model's
    # sampling controls. Merge them explicitly so CLI overrides are audited.
    config = GenerateConfig(**model['settings']).merge(
        active._resolve_config(GenerateConfig(max_retries=0)))
    validate_effective_settings(model, config)
    record = {'attempt': len(records) + 1, 'probe': probe,
              'transport_policy': TRANSPORT_VERSION, 'sdk_total_attempts_allowed':1,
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
        record['adapter_synthetic_text_removed']=getattr(native.api,'e01_adapter_synthetic_text_removed',False)
        record.update(response_id=output.response_id,
                      resolved_model=output.model,
                      usage=output.usage.model_dump(exclude_none=True) if output.usage else None)
        if output.usage:
            record['native_usage']=dict(record['usage'])
            record['usage'],disclosed=billing_usage(model,record['usage'],raw)
            record['actual_cost_usd']=disclosed
        if output.usage:
            if output.usage.total_cost is not None:record['actual_cost_usd'] = output.usage.total_cost
            raw_usage = raw.get('usage', {}) if raw else {}
            if record['actual_cost_usd'] is None and isinstance(raw_usage.get('cost'), (int, float)):
                record['actual_cost_usd'] = raw_usage['cost']
            price = (model.get('endpoint_evidence', {}).get('pricing')
                     or model.get('direct_pricing_usd_per_token'))
            if price:
                u=record['usage']
                if u.get('output_tokens') is not None:
                    record['estimated_cost_usd'] = (sum(u.get(k) or 0 for k in ('input_tokens','input_tokens_cache_read','input_tokens_cache_write')) * float(price['prompt'])
                                                    + u['output_tokens'] * float(price['completion']))
        record.update(response_identity(model, output, raw))
        record['status'] = 'verified'
        return output
    except Exception as error:
        record.update(status='failed', error_type=type(error).__name__,
                      infrastructure_error=infrastructure_error(error))
        raise
    finally:
        if record['status'] == 'started':
            record.update(status='interrupted', error_type='CancelledOrInterrupted')
        record['elapsed_seconds'] = perf_counter() - start
        from political_affinity.orchestration_task import request_checkpoint
        await request_checkpoint('finished', record)
