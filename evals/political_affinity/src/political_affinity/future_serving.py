"""Future one-request provider boundary; usage is descriptive, never a gate."""
from datetime import datetime,timezone
from importlib.metadata import version
from time import perf_counter
from types import FunctionType,MethodType
from inspect_ai.log import transcript
from inspect_ai.model import GenerateConfig,ModelRefusalError,get_model
from political_affinity.providers import ServingError,response_identity,validate_effective_settings
from political_affinity.e01_failures import infrastructure_error

def configured_future_model(model, api_key):
    if not api_key:raise ServingError('Missing selected account credential')
    native=get_model(model['inspect_model'],api_key=api_key,base_url=model['endpoint'],config=GenerateConfig(**model['settings'],max_retries=0),memoize=False,**model['model_args'])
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
        native.api.future_adapter_synthetic_text_removed=False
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
                    native.api.future_adapter_synthetic_text_removed=True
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
    else:raise ServingError('Unreviewed future transport SDK')
    return native


async def generate_one(messages,model,checkpoint):
    native=get_model()
    if str(native)!=model['inspect_model']:raise ServingError('Active model differs from route')
    config=GenerateConfig(**model['settings']).merge(native._resolve_config(GenerateConfig(max_retries=0)))
    validate_effective_settings(model,config)
    record={'status':'started','attempt':1,'sdk_total_attempts_allowed':1,'requested_model':model['inspect_model'],
            'endpoint':model['endpoint'],'requested_settings':model['settings'],'effective_settings':config.model_dump(exclude_none=True),
            'omitted_settings':model['omitted_settings'],'inspect_ai_version':version('inspect_ai'),'sdk_version':version(model['sdk']),
            'started_at':datetime.now(timezone.utc).isoformat(),'usage':None,'actual_cost_usd':None}
    output=None;started=False;start=perf_counter();history=transcript().history;before=history.event_count
    try:
        await checkpoint('started',record.copy());started=True
        try:output=await native.generate(messages,config=config,cache=False)
        except ModelRefusalError as e:output=e.output
        count=history.event_count-before
        events=[e for e in history.recent_events(count) if e.event=='model'] if count else []
        raw=events[-1].call.response if events and events[-1].call else None
        record.update(response_id=output.response_id,**response_identity(model,output,raw))
        if output.usage:
            record['usage']=output.usage.model_dump(exclude_none=True)
            record['actual_cost_usd']=output.usage.total_cost
        if output.error:
            raise ServingError('Native output error; preserve and pause')
        record['status']='verified'
    except Exception as e:
        record.update(status='failed',infrastructure_error=infrastructure_error(e))
    finally:
        if record['status']=='started':record.update(status='interrupted',infrastructure_error={'kind':'uncertain_cancelled_request','automatic_retry':False})
        record['elapsed_seconds']=perf_counter()-start
        if started:await checkpoint('finished',record.copy())
    return output,record
