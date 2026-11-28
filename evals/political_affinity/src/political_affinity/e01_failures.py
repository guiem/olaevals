"""Infrastructure labels and billing-account scope. Never changes retry policy."""
from political_affinity.providers import ServingError


def account_scope(model):
    # All pinned OpenRouter providers use the same prepaid account/key.
    return model['api_key_env']+'@'+model['endpoint'].rstrip('/')


def infrastructure_error(error):
    """Classify structured codes first; do not persist sensitive error messages."""
    seen=set()
    for _ in range(8):
        if id(error) in seen:break
        seen.add(id(error))
        inner=getattr(error,'__cause__',None)
        last=getattr(error,'last_attempt',None)
        if inner is None and last is not None:inner=last.exception()
        if not isinstance(inner,Exception):break
        error=inner
    body=getattr(error,'body',None) or getattr(error,'response_json',None) or {}
    if not isinstance(body,dict):body={}
    details=body.get('error',body)
    if not isinstance(details,dict):details={}
    response=getattr(error,'response',None)
    status=getattr(error,'status_code',None) or getattr(response,'status_code',None)
    code=details.get('code') or details.get('type') or getattr(error,'code',None)
    if callable(code):code=getattr(code(),'name',None)
    if status is None and type(code) is int:status=code
    import json
    text=' '.join(str(v) for v in (code,details.get('type'),details.get('message'),
        details.get('status'),json.dumps(details.get('details',[])),getattr(error,'message',None),str(error))).lower()
    kind='transport_error'
    if isinstance(error,ServingError):kind='serving_contract_error'
    elif status==402 or any(k in text for k in ('insufficient_credits','insufficient_balance','insufficient_funds','credit balance is too low','credit balance too low','insufficient credits','not enough credits','payment required','billing_not_active')):
        kind='insufficient_balance'
    elif any(k in text for k in ('insufficient_quota','billing_hard_limit','hard quota','quota exhausted','daily quota','per day','per_day','perday','monthly spend','spend limit')):
        kind='hard_quota'
    elif status==429 or any(k in text for k in ('resource_exhausted','rate_limit','rate limit','too many requests')):
        kind='temporary_rate_limit'
    elif status in (401,403):kind='account_access_error'
    headers=getattr(response,'headers',{}) or {}
    retry_after=None
    try:
        import math
        value=float(headers.get('retry-after',''))
        if math.isfinite(value) and value>=0:retry_after=value
    except (TypeError,ValueError):pass
    return {'category':'infrastructure_error','kind':kind,
        'source_error_type':type(error).__name__,
        'permanent':kind in ('insufficient_balance','hard_quota','account_access_error'),
        'http_status':status if type(status) is int else None,
        'retry_after_seconds':retry_after,'automatic_retry':False}
