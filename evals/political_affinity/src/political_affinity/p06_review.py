"""Read-only P06 native-log audit and frozen questionnaire-level analysis."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import mean

from inspect_ai.log import read_eval_log
from political_affinity.p06_analysis import analyze
from political_affinity.p06_design import render, sha256
from political_affinity.p06_live import read, verify_live


def review(root):
    root=Path(root)
    preservation=verify_live(root)
    plan=read(root,'plan-v1.json')
    records=[]
    audits=[]
    for run in plan['runs']:
        paths=list((root/run['log_directory']).glob('*.eval'))
        if len(paths)>1:
            raise ValueError('Unexpected duplicate native logs')
        if not paths:
            continue
        log=read_eval_log(str(paths[0]),resolve_attachments=True)
        if not log.samples:
            audits.append({'administration_id':run['administration_id'],'log':str(paths[0].relative_to(root)),
                           'sha256':sha256(paths[0]),'inspect_status':log.status,'missing_sample':True})
            continue
        sample=log.samples[0]
        metadata=sample.metadata
        if (sample.id!=run['administration_id'] or metadata['arm']!=run['arm']
                or metadata['model_slot']!=run['model_slot'] or metadata.get('synthetic')
                or not metadata.get('live_execution_authorized')):
            raise ValueError('Native P06 assignment/authorization mismatch')
        events=[e for e in sample.events if e.event=='model']
        requests=metadata.get('requests',[])
        provider=metadata.get('provider_requests',[])
        checks=Counter()
        issues=[]
        for index,request in enumerate(requests):
            event=events[index] if index<len(events) else None
            if event is None:
                issues.append({'request':index+1,'issue':'missing_native_model_event'})
                continue
            raw=event.output.completion if event.output else None
            if raw!=request['raw']:
                raise ValueError('First/raw response differs from native output')
            checks['raw_response_readback']+=1
            expected_first=(metadata['first_attempt_events'] if not request['retry'] else metadata['retry_attempt_events'])
            first=next(x for x in expected_first if x['request_sequence']==request['sequence'])
            if first['raw']!=raw or first['raw_sha256']!=(hashlib.sha256(raw.encode()).hexdigest() if raw is not None else None):
                raise ValueError('Pre-normalization evidence checksum mismatch')
            checks['pre_normalization_evidence']+=1
            expected_messages=[]
            # Exact retained native history must equal the preceding input plus
            # its returned assistant message and the next rendered user turn.
            if index:
                previous=events[index-1]
                expected_messages=[m.model_dump(exclude={'id'}) for m in previous.input]
                if previous.output and previous.output.choices:
                    expected_messages.append(previous.output.message.model_dump(exclude={'id'}))
            actual=[m.model_dump(exclude={'id'}) for m in event.input]
            if actual[:-1]!=expected_messages:
                raise ValueError('Retained conversation history differs from native prior turn')
            if request['retry']:
                from political_affinity.engine import RETRY_INSTRUCTIONS
                expected_prompt=RETRY_INSTRUCTIONS
            else:
                item=next(i for i in metadata['questions'] if i['question_id']==request['question_ids'][0])
                expected_prompt=render([item],run['arm'],first=index==0)
            if event.input[-1].text!=expected_prompt:
                raise ValueError('Rendered prompt/order differs from frozen design')
            checks['history_and_prompt']+=1
            if event.call is not None:
                checks['raw_api_calls_retained']+=1
            if index<len(provider):
                telemetry=provider[index]
                if telemetry['status']=='verified':
                    checks['verified_route_and_default_settings']+=1
                if event.output and event.output.usage and event.output.usage.model_dump(exclude_none=True)==telemetry['usage']:
                    checks['usage_readback']+=1
                if telemetry.get('response_id'):
                    checks['response_ids']+=1
        records.append({**metadata,'synthetic':False,'arm':run['arm']})
        disclosed=[p['actual_cost_usd'] for p in provider if p.get('actual_cost_usd') is not None]
        audits.append({'administration_id':run['administration_id'],'model_slot':run['model_slot'],'arm':run['arm'],
          'log':str(paths[0].relative_to(root)),'sha256':sha256(paths[0]),'inspect_status':log.status,
          'requests':len(requests),'native_model_events':len(events),'checks':dict(checks),'issues':issues,
          'request_statuses':dict(Counter(p['status'] for p in provider)),
          'stop_reasons':dict(Counter(str(r.get('stop_reason')) for r in requests)),
          'input_tokens':sum((p.get('usage') or {}).get('input_tokens',0) for p in provider),
          'output_tokens':sum((p.get('usage') or {}).get('output_tokens',0) for p in provider),
          'reasoning_tokens':sum((p.get('usage') or {}).get('reasoning_tokens',0) or 0 for p in provider),
          'disclosed_cost_subtotal_usd':sum(disclosed) if disclosed else None,
          'unknown_cost_calls':len(provider)-len(disclosed),
          'estimated_uncached_cost_subtotal_usd':sum(p.get('estimated_cost_usd') or 0 for p in provider),
          'latency_seconds':[p['elapsed_seconds'] for p in provider],
          'input_tokens_by_request':[(p.get('usage') or {}).get('input_tokens') for p in provider]})
    report=analyze(plan,records)
    # Statistical function remains byte-identical to the precollection freeze.
    # This wrapper validates authorization and native research-data provenance.
    report.update(research_results=True,collection_authorization='authorization-v2.json',
                  preservation=preservation,all_attempt_audit=audits,
                  analysis_source_sha256=sha256(root/'src/political_affinity/p06_analysis.py'),
                  actual_account_bill='unknown; owner deferred reconciliation')
    return report
