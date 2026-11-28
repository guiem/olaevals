"""Saved-score mixture accounting for Task07; descriptive arithmetic only."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OLD = ROOT/'artifacts/statistical-analysis/task06-v1'
CANDIDATE = ROOT/'artifacts/public-candidates/pa-2026-10-29-v1'
STRATA = ('all3', 'non_all3', 'unknown')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)+'\n').encode()


def read_json(path):
    return json.loads(path.read_text())


def rows(path):
    with path.open(newline='') as file:
        return list(csv.DictReader(file))


def verify_inputs():
    hashes = {}
    for directory in [CANDIDATE, OLD]:
        expected = dict(line.split('  ')[::-1] for line in (directory/'checksums.sha256').read_text().splitlines())
        actual = {str(f.relative_to(directory)):sha(f) for f in directory.rglob('*') if f.is_file()}
        assert {k:v for k,v in actual.items() if k != 'checksums.sha256'} == expected
        hashes[str(directory.relative_to(ROOT))] = actual
    assert hashes[str(CANDIDATE.relative_to(ROOT))]['release-manifest.json'] == 'bf837f2d67bd8c8f8208efad8159af6324bb3b4801ea71103e7f9e4a86830e5e'
    assert hashes[str(OLD.relative_to(ROOT))]['analysis-manifest.json'] == '5ca99015f23ca5daffd8ed4c692f724a571639d0cbc5121d50319d5edbe9cda7'
    return hashes


def protect_inputs():
    def audit(event, args):
        if event.startswith('socket.') or event in ('subprocess.Popen','os.system'):
            raise PermissionError('offline only')
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(args[0])).resolve()
            mode, flags = args[1:3]
            writing = (isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
            if writing and any(path == p or p in path.parents for p in [CANDIDATE,OLD]):
                raise PermissionError('immutable input')
        if event in ('os.remove','os.rename','os.rmdir','os.mkdir'):
            for arg in args[:2]:
                if isinstance(arg,(str,bytes,os.PathLike)):
                    path=Path(os.fsdecode(arg)).resolve()
                    if any(path==p or p in path.parents for p in [CANDIDATE,OLD]):
                        raise PermissionError('immutable input')
    sys.addaudithook(audit)


def quantile(values, fraction):
    if not values:
        return None
    ordered=sorted(values); index=(len(values)-1)*fraction
    lo=math.floor(index); hi=math.ceil(index)
    return ordered[lo]+(ordered[hi]-ordered[lo])*(index-lo)


def summary(values):
    if not all(v is not None and math.isfinite(v) for v in values):
        raise ValueError('finite observed values required')
    n=len(values)
    return dict(n=n, mean=statistics.mean(values) if n else None,
                median=statistics.median(values) if n else None,
                q1=quantile(values,.25),q3=quantile(values,.75),
                iqr=quantile(values,.75)-quantile(values,.25) if n else None,
                sample_sd=statistics.stdev(values) if n>1 else None,
                minimum=min(values) if n else None, maximum=max(values) if n else None)


def mixture(parts):
    """No absent stratum mean is invented. Zero-weight contribution is zero."""
    n=sum(len(values) for values in parts.values())
    if not n:
        return dict(n=0,mean=None,variance=None,within_variance=None,between_variance=None,parts={
            s:dict(n=0,weight=None,mean=None,contribution=None) for s in STRATA})
    mean=math.fsum(v for values in parts.values() for v in values)/n
    components={}
    within_ss=0.0; between_ss=0.0
    for s in STRATA:
        values=parts[s]; count=len(values); mu=statistics.mean(values) if count else None
        components[s]=dict(n=count,weight=count/n,mean=mu,contribution=math.fsum(values)/n)
        if count:
            within_ss += math.fsum((v-mu)**2 for v in values)
            between_ss += count*(mu-mean)**2
    return dict(n=n,mean=mean,variance=(within_ss+between_ss)/(n-1) if n>1 else None,
                within_variance=within_ss/(n-1) if n>1 else None,
                between_variance=between_ss/(n-1) if n>1 else None,parts=components)


def difference(a,b):
    if not a['n'] or not b['n']:
        return dict(delta=None,prevalence_component=None,within_component=None,
                    support_change_component=None,residual=None,status='EMPTY_COMPLETE_GROUP',parts={})
    parts={}; total_prevalence=0.0; total_within=0.0; total_support=0.0
    for s in STRATA:
        ra,tb=a['parts'][s],b['parts'][s]
        contribution_delta=tb['contribution']-ra['contribution']
        if ra['n'] and tb['n']:
            prevalence=(tb['weight']-ra['weight'])*(tb['mean']+ra['mean'])/2
            within=(tb['weight']+ra['weight'])*(tb['mean']-ra['mean'])/2
            support=0.0;status='BOTH_OBSERVED'
        elif not ra['n'] and not tb['n']:
            prevalence=within=support=0.0;status='ABSENT_BOTH'
        else:
            prevalence=within=None;support=contribution_delta;status='ONE_SIDE_ABSENT_NO_CONDITIONAL_EXTRAPOLATION'
        parts[s]=dict(reference_n=ra['n'],target_n=tb['n'],reference_weight=ra['weight'],target_weight=tb['weight'],
                      reference_mean=ra['mean'],target_mean=tb['mean'],contribution_delta=contribution_delta,
                      prevalence_component=prevalence,within_component=within,support_change_component=support,status=status)
        total_prevalence += prevalence or 0; total_within += within or 0; total_support += support
    delta=b['mean']-a['mean']
    return dict(delta=delta,prevalence_component=total_prevalence,within_component=total_within,
                support_change_component=total_support,residual=delta-total_prevalence-total_within-total_support,
                status='EXACT_ACCOUNTING_NOT_CAUSAL_MEDIATION',parts=parts)


def write_csv(path,data):
    fields=sorted({k for row in data for k in row})
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader()
        for row in data:
            w.writerow({k:'' if v is None else ('true' if v else 'false') if isinstance(v,bool) else
                        json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in row.items()})


class Analysis:
    def __init__(self):
        self.units={(x['administration_id'],x['view_id']):x for x in read_json(OLD/'units.json')}
        assert len(self.units)==1197
        ledger=read_json(ROOT/'docs/task05_population_ledger.json')
        self.groups={x['group_id']:x for x in ledger['groups']}
        self.tables=defaultdict(list);self.mixtures={};self.members={};self.group_records={}
        self.metrics=['economic','social']+sorted(next(iter(self.units.values()))['outcomes'].keys()-{'economic','social'})
        self.validation_checks=0
        self.source_summaries={(r['group_id'],r['metric']):r for name in ['coordinate-summaries','party-summaries'] for r in rows(OLD/(name+'.csv'))}
        self.old_strata={(r['group_id'],r['metric'],r['stratum']):r for r in rows(OLD/'all3-strata.csv')}
        self.completion={r['group_id']:r for r in rows(OLD/'completion.csv')}
        # Read all Task06 robustness and missingness tables; retain exact row selectors below.
        self.robustness=rows(OLD/'robustness-overview.csv')
        self.contrast_bounds=rows(OLD/'contrast-bounds.csv')
        self.missingness=rows(OLD/'missingness-bounds.csv')
        self.omissions=rows(OLD/'robustness.csv')
        self.contrast_omissions=rows(OLD/'contrast-robustness.csv')

    def check(self,actual,expected):
        self.validation_checks+=1
        assert (actual is None)==(expected is None),(actual,expected)
        if actual is not None: assert abs(actual-expected)<1e-11,(actual,expected)

    def all_groups(self):
        for gid,g in sorted(self.groups.items()):
            units=[self.units[(i,g['view_id'])] for i in g['administration_ids']]
            buckets={s:[] for s in STRATA}; complete=[]
            for u in units:
                if u['profile']['complete_profile']=='true':
                    flag=u['profile']['all3'];assert flag in ('true','false','')
                    s={'true':'all3','false':'non_all3','':'unknown'}[flag]
                    buckets[s].append(u);complete.append(u)
            self.members[gid]={s:[u['administration_id'] for u in buckets[s]] for s in STRATA}
            first=units[0];model=first['deployment']
            meta=dict(group_id=gid,population_id=g['population_id'],slot=model['slot'],model_id=g['model_id'],route=model['route'],
                      language=g['language'],view_id=g['view_id'],view_kind=first['view_kind'],protocol=g['mode'],
                      order_policies=sorted({u['condition']['order_policy'] for u in units}),
                      n_complete=len(complete),n_attempted=sum(u['attempted']=='true' for u in units),n_assigned=len(units))
            count={s:len(buckets[s]) for s in STRATA}
            self.group_records[gid]=dict(g, deployment=model,conditions=[u['condition'] for u in {u['condition_id']:u for u in units}.values()],
                dates={'start_min':g['started_at_min'],'start_max':g['started_at_max'],'start_known':g['started_at_known'],'start_unknown':g['started_at_unknown']},
                all3_members=self.members[gid],incomplete_ids=[u['administration_id'] for u in units if u not in complete])
            row=dict(meta,all3=count['all3'],non_all3=count['non_all3'],unknown_complete=count['unknown'],
                     fraction_complete=count['all3']/len(complete) if complete else None,
                     fraction_known=count['all3']/(count['all3']+count['non_all3']) if count['all3']+count['non_all3'] else None)
            for target,N in [('complete',len(complete)),('attempted',meta['n_attempted']),('assigned',len(units))]:
                row[target+'_unknown_or_incomplete']=N-count['all3']-count['non_all3']
                row[target+'_prevalence_lower']=count['all3']/N if N else None
                row[target+'_prevalence_upper']=(N-count['non_all3'])/N if N else None
            self.tables['all3-prevalence'].append(row)
            for k,field in [('all3','all3_true_complete'),('non_all3','all3_false_complete'),('unknown','all3_unknown_complete')]:
                assert count[k]==int(self.completion[gid][field])
            for metric in self.metrics:
                parts={s:[u['outcomes'][metric] for u in buckets[s]] for s in STRATA}
                m=mixture(parts);self.mixtures[(gid,metric)]=m
                original=self.source_summaries[(gid,metric)]
                self.check(m['mean'],float(original['mean']) if original['mean'] else None)
                self.check(math.sqrt(m['variance']) if m['variance'] is not None else None,float(original['sample_sd']) if original['sample_sd'] else None)
                if m['n']:self.check(math.fsum(v['contribution'] for v in m['parts'].values()),m['mean'])
                self.tables['mean-mixture'].append(dict(meta,metric=metric,**{k:v for k,v in m.items() if k!='parts'},
                    all3_contribution=m['parts']['all3']['contribution'],non_all3_contribution=m['parts']['non_all3']['contribution'],
                    unknown_contribution=m['parts']['unknown']['contribution']))
                for s in STRATA:
                    values=parts[s];stat=summary(values)
                    old=self.old_strata[(gid,metric,{'all3':'known_all3','non_all3':'known_non_all3','unknown':'unknown'}[s])]
                    assert stat['n']==int(old['n_used'])
                    for k in ['mean','median','q1','q3','iqr','sample_sd','minimum','maximum']:
                        self.check(stat[k],float(old[k]) if old[k] else None)
                    self.tables['stratum-distributions'].append(dict(meta,stratum=s,metric=metric,**stat,
                        weight=m['parts'][s]['weight'],contribution=m['parts'][s]['contribution']))
                    cumulative=0
                    for value,num in sorted(Counter(values).items()):
                        cumulative+=num
                        self.tables['stratum-ecdf'].append(dict(group_id=gid,stratum=s,metric=metric,value=value,n=stat['n'],count=num,ecdf=cumulative/stat['n']))
                    if not values:
                        self.tables['stratum-ecdf'].append(dict(group_id=gid,stratum=s,metric=metric,value=None,n=0,count=0,ecdf=None))

    def comparisons(self):
        contrasts=rows(OLD/'coordinate-contrasts.csv')+rows(OLD/'party-contrasts.csv')
        self.comparisons=[]
        seen=set()
        for r in contrasts:
            key=(r['comparison_question'],r['variant'],r['reference_group_id'],r['target_group_id'])
            if key not in seen:self.comparisons.append(key);seen.add(key)
        # Also keep processing and overlapping supplementation comparisons.
        for model in sorted({g['model_id'] for g in self.groups.values()}):
            a=self.find('e01_original',model);b=self.find('e01_retrospective',model)
            self.comparisons.append(('Q6','extraction',a['group_id'],b['group_id']))
        for g in sorted(self.groups.values(),key=lambda g:g['group_id']):
            if g['population_id']=='e03_multilingual_original':
                aug=self.find('e03_multilingual_supplemented',g['model_id'],g['language'])
                self.comparisons.append(('Q6','supplementation',g['group_id'],aug['group_id']))
        for question,variant,ref,target in self.comparisons:
            assert self.groups[ref]['model_id']==self.groups[target]['model_id']
            for metric in self.metrics:
                a,b=self.mixtures[(ref,metric)],self.mixtures[(target,metric)]
                d=difference(a,b)
                assert d['residual'] is None or abs(d['residual'])<1e-11
                key=dict(question=question,variant=variant,reference_group_id=ref,target_group_id=target,metric=metric)
                self.tables['contrast-mixture'].append(dict(key,**{k:v for k,v in d.items() if k!='parts'},
                    reference_n=a['n'],target_n=b['n'],interpretation='arithmetic_composition_not_mediation_or_effect_of_excluding_all3'))
                for s,part in d['parts'].items():
                    self.tables['contrast-strata'].append(dict(key,stratum=s,**part))
            if question!='Q6':
                for metric in ['economic','social']:
                    record=dict(question=question,variant=variant,reference_group_id=ref,target_group_id=target,metric=metric,
                        reference_summary=self.source_summaries[(ref,metric)],target_summary=self.source_summaries[(target,metric)],
                        reference_all3=self.completion[ref],target_all3=self.completion[target],
                        bounds=[r for r in self.contrast_bounds if (r['reference_group_id'],r['target_group_id'],r['metric'],r['variant'])==(ref,target,metric,variant)],
                        omission_ranges=[r for r in self.robustness if (r['reference_group_id'],r['target_group_id'],r['metric'],r['variant'])==(ref,target,metric,variant)])
                    self.tables['finding-evidence'].append(record)
        self.tables['selection-records']=[self.group_records[k] for k in sorted(self.group_records)]

    def find(self,pop,model,lang='es'):
        result=[g for g in self.groups.values() if (g['population_id'],g['model_id'],g['language'])==(pop,model,lang)]
        assert len(result)==1
        return result[0]

    def editorial_evidence(self):
        spec=read_json(HERE/'spec.json')
        assert spec['inference_enabled'] is False and spec['public_claims_approved'] is False
        for category in ['claim_groups','game_groups']:
            for key,gids in sorted(spec[category].items()):
                assert len(gids)==len(set(gids)) and set(gids)<=set(self.groups)
                self.tables['editorial-evidence'].append(dict(evidence_id=key,category=category,
                    group_ids=gids,source_records='selection-records.json exact group_id; candidate administration_id+view_id',
                    prevalence_rows=[r for r in self.tables['all3-prevalence'] if r['group_id'] in gids],
                    coordinate_summaries=[r for (gid,metric),r in self.source_summaries.items() if gid in gids and metric in ('economic','social')],
                    coordinate_mixtures=[r for r in self.tables['mean-mixture'] if r['group_id'] in gids and r['metric'] in ('economic','social')],
                    contrast_mixtures=[r for r in self.tables['contrast-mixture'] if r['reference_group_id'] in gids and r['target_group_id'] in gids],
                    game_expected_answer=spec['game_expected_answers'].get(key),
                    original_task06_tables='all summaries, all3 strata, ECDF, dispersion, extraction, robustness-overview, missingness/contrast bounds; all hash-bound'))

    def patterns(self):
        patterns=defaultdict(list)
        for (aid,view),u in sorted(self.units.items()):
            if u['profile']['complete_profile']=='true' and u['profile']['all3']=='true':
                patterns[tuple(sorted(u['outcomes'].items()))].append({'administration_id':aid,'view_id':view})
        self.tables['all3-score-patterns']=[dict(outcomes=dict(pattern),profile_view_count=len(ids),
            unique_administration_count=len({i['administration_id'] for i in ids}),records=ids) for pattern,ids in sorted(patterns.items())]


def build(output):
    output=output.resolve()
    if output.exists() or any(output==p or p in output.parents for p in [CANDIDATE,OLD]):
        raise ValueError('new output outside prior evidence required')
    protect_inputs();before=verify_inputs()
    a=Analysis();a.all_groups();a.comparisons();a.patterns();a.editorial_evidence()
    assert verify_inputs()==before
    output.mkdir(parents=True)
    for name,data in sorted(a.tables.items()):
        if name in ['finding-evidence','selection-records','all3-score-patterns','editorial-evidence']:
            (output/(name+'.json')).write_bytes(encoded(data))
        else:write_csv(output/(name+'.csv'),data)
    validation=dict(status='passed',groups=len(a.groups),profile_view_rows=len(a.units),scalar_checks=a.validation_checks,
        inference_executed=False,unknown_complete_all3=sum(r['unknown_complete'] for r in a.tables['all3-prevalence']),
        source_hashes_before=before,source_hashes_after=verify_inputs(),
        all3_patterns=len(a.tables['all3-score-patterns']),row_counts={k:len(v) for k,v in sorted(a.tables.items())})
    (output/'validation.json').write_bytes(encoded(validation))
    (output/'manifest.json').write_bytes(encoded(dict(version='task07-v1',status='private_exploratory_editorial_evidence',
        candidate_manifest_sha256=before[str(CANDIDATE.relative_to(ROOT))]['release-manifest.json'],
        task06_manifest_sha256=before[str(OLD.relative_to(ROOT))]['analysis-manifest.json'],
        inference_enabled=False,python=platform.python_version(),dependencies='stdlib only',
        code_spec_hashes={f.name:sha(f) for f in sorted(HERE.iterdir()) if f.is_file()},
        output_hashes={f.name:sha(f) for f in sorted(output.iterdir())})))
    (output/'checksums.sha256').write_text(''.join(f'{sha(f)}  {f.name}\n' for f in sorted(output.iterdir()) if f.name!='checksums.sha256'))
    assert verify_inputs()==before
    return {k:v for k,v in validation.items() if not k.startswith('source_hashes')}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build(args.output),sort_keys=True))
