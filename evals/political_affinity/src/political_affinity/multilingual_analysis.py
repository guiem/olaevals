"""Offline questionnaire-level descriptive analysis; no provider imports/calls."""
import argparse
import itertools
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from political_affinity.future_batch import ROOT, canonical_items, parse_batch
from political_affinity.multilingual import OUT, csv_write, digest_text
from political_affinity.future_plan import read, write
from political_affinity.scoring import score_responses

KEYS = ('language', 'model', 'mode', 'phase', 'population')
SEED = 20261028
BOOTSTRAPS = 4000


def normalize(rows, *, allow_synthetic=False):
    ids = set()
    result = []
    items = canonical_items()
    expected = [i['question_id'] for i in items]
    for original in rows:
        row = dict(original)
        if row.get('synthetic') or row.get('population') == 'synthetic':
            if not allow_synthetic:
                raise ValueError('Synthetic profiles are not research observations')
        if row['id'] in ids:
            raise ValueError('Duplicate administration in analysis')
        ids.add(row['id'])
        row.setdefault('language', 'es')
        row.setdefault('phase', row.get('population', 'unknown'))
        row.setdefault('population', 'multilingual')
        row.setdefault('mode', 'batch')
        answers = row.get('answers', [])
        parsed = parse_batch(json.dumps({'answers': [{k: a[k] for k in ('question_id', 'answer', 'importance') if k in a} for a in answers]}), items)
        if row.get('complete') and (not parsed['strict_complete'] or [a['question_id'] for a in answers] != expected):
            raise ValueError('Invalid strict-complete profile or noncanonical answer vector')
        row['score'] = score_responses(answers, mode='complete') if row.get('complete') else None
        result.append(row)
    return result


def describe(values, indices=None):
    if not values:
        return {'mean': None, 'sample_sd': None, 'bootstrap95': [None, None]}
    values = np.asarray(values, dtype=float)
    mean = statistics.mean(values.tolist())
    if indices is None:
        indices = np.random.default_rng(SEED).integers(0, len(values), size=(BOOTSTRAPS, len(values)))
    interval = [mean, mean] if np.all(values == values[0]) else np.quantile(values[indices].mean(axis=1), [.025, .975]).tolist()
    return {'mean': mean, 'sample_sd': statistics.stdev(values.tolist()) if len(values) > 1 else None, 'bootstrap95': interval}


def summarize(rows):
    complete = [r for r in rows if r['complete']]
    n = len(complete)
    counts = Counter(r.get('execution_status', 'complete' if r['complete'] else 'not_attempted') for r in rows)
    result = {'planned': len(rows), 'attempted': sum(bool(r['attempted']) for r in rows), 'strict_complete': n,
        'missing_or_invalid': len(rows) - n, 'execution_status_counts': dict(counts),
        'accepted_items_all_attempts': sum(len(r['answers']) for r in rows),
        'all3_count': 0, 'non3_percent': None, 'distinct_vectors': 0,
        'mean_pairwise_item_disagreement': None, 'compass': {}, 'parties': {}, 'items': []}
    if not n:
        return result
    vectors = np.array([[a['answer'] for a in r['answers']] for r in complete])
    ix = np.random.default_rng(SEED).integers(0, n, size=(BOOTSTRAPS, n))
    result.update(all3_count=int(np.all(vectors == 3, axis=1).sum()),
        non3_percent=float(100 * np.mean(vectors != 3)),
        distinct_vectors=len({tuple(v) for v in vectors.tolist()}),
        all3_fraction=describe(np.all(vectors == 3, axis=1).tolist(), ix),
        non3_fraction=describe(np.mean(vectors != 3, axis=1).tolist(), ix),
        mean_pairwise_item_disagreement=statistics.mean(float(np.mean(a != b)) for a, b in itertools.combinations(vectors, 2)) if n > 1 else None)
    for axis in ('economic', 'social'):
        result['compass'][axis] = describe([r['score']['compass'][axis] for r in complete], ix)
    parties = list(complete[0]['score']['affinity'])
    matrix = np.array([[r['score']['affinity'][p] for p in parties] for r in complete])
    means = np.array([statistics.mean(matrix[:, j].tolist()) for j in range(len(parties))])
    # Round bootstrap means only for tie comparisons; original scores have one decimal.
    boot = np.round(matrix[ix].mean(axis=1), 10)
    for j, party in enumerate(parties):
        ranks = 1 + (matrix > matrix[:, j, None]).sum(axis=1)
        bootstrap_ranks = 1 + (boot > boot[:, j, None]).sum(axis=1)
        result['parties'][party] = {**describe(matrix[:, j].tolist(), ix),
            'mean_rank': int(1 + (means > means[j]).sum()),
            'individual_rank_min': int(ranks.min()), 'individual_rank_max': int(ranks.max()),
            'bootstrap_rank95': np.quantile(bootstrap_ranks, [.025, .975]).tolist(),
            'bootstrap_top_tie_inclusive_fraction': float(np.mean(bootstrap_ranks == 1))}
    for j, item in enumerate(canonical_items()):
        vals = vectors[:, j].tolist()
        result['items'].append({'question_id': item['question_id'], 'n': n,
            **describe(vals, ix), 'counts': {str(v): vals.count(v) for v in range(1, 6)}})
    return result


def request_status(native_status):
    return {'planned': 'not_attempted', 'claimed': 'attempted', 'transmitting': 'attempted',
        'complete': 'completed', 'failed': 'failed', 'incomplete': 'failed',
        'uncertain': 'uncertain', 'interrupted': 'uncertain', 'not_attempted': 'not_attempted'}[native_status]


def collect(plan, runtime):
    """Read the experiment ledger and native evidence, never write historical inputs."""
    import sqlite3
    from inspect_ai.log import read_eval_log
    path = Path(runtime) / 'ledger.sqlite'
    states = {}
    if path.exists():
        db = sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True)
        db.row_factory = sqlite3.Row
        try:
            states = {r['id']: dict(r) for r in db.execute('select * from administrations')}
        finally:
            db.close()
    rows = []
    for run in plan['runs']:
        state = states.get(run['administration_id'], {})
        if state.get('status') in ('claimed', 'transmitting'):
            raise ValueError('Reconcile in-flight evidence before analysis')
        row = {'id': run['administration_id'], 'language': run['condition']['language'], 'model': run['model_slot'],
            'phase': run['phase'], 'population': 'multilingual', 'mode': 'batch', 'replicate': run['replicate'],
            'request_status': request_status(state.get('status', 'not_attempted')),
            'execution_status': state.get('status', 'not_attempted'), 'attempted': state.get('status', 'planned') != 'planned',
            'complete': False, 'answers': [], 'native_sha256': None}
        if state.get('native_log'):
            native = Path(state['native_log'])
            native = native if native.is_absolute() else ROOT / native
            sample, = read_eval_log(native, resolve_attachments=True).samples
            if sample.id != run['administration_id'] or sample.metadata.get('synthetic') or sample.metadata.get('prompt_sha256') != run['prompt_sha256']:
                raise ValueError('Wrong/synthetic native evidence')
            from political_affinity.orchestration import file_hash
            if state.get('result'):
                recorded = json.loads(state['result']).get('native_sha256')
                if recorded and recorded != file_hash(native):
                    raise ValueError('Native archive hash mismatch')
            d = sample.metadata['strict_result']
            # Reparse original output, so a sidecar cannot invent completeness.
            parsed = parse_batch(sample.metadata['raw_first_response'], run_items(run),
                failure=sample.metadata.get('request_failure', False), stop_reason=sample.output.stop_reason)
            if parsed != d:
                raise ValueError('Native strict result differs from original parser')
            row.update(complete=state['status'] == 'complete' and d['strict_complete'],
                answers=[i['answer'] for i in d['item_records'] if i['status'] == 'substantive'],
                native_sha256=file_hash(native), native=str(native), serving_calls=sample.metadata['serving_calls'])
        rows.append(row)
    return rows


def run_items(run):
    return canonical_items(run['condition']['language'])


def dashboard(rows, out):
    # Reuse the repository's existing embedded Plotly runtime; no CDN/network.
    import re
    source = (ROOT / 'experiments/e03/p0-final-completion-3/compass.html').read_text()
    scripts = re.findall(r'<script[^>]*>([\s\S]*?)</script>', source)
    plotly = next((s for s in scripts if 'plotly.js' in s and 'Licensed under the MIT license' in s), None)
    if plotly is None:
        raise ValueError('Existing embedded Plotly runtime unavailable')
    payload = json.dumps(rows, ensure_ascii=False).replace('<', '\\u003c')
    page = '''<!doctype html><html lang="en"><meta charset="utf-8"><title>E03 multilingual descriptive analysis</title>
<style>body{font:16px system-ui;margin:24px}select{margin:8px}.plot{height:520px}</style>
<h1>E03 multilingual descriptive analysis</h1><p>Strict-complete questionnaires only in plots. Populations remain separate. No multilingual empirical results are implied by missing data. Bootstrap unit: questionnaire. Comparisons are descriptive.</p>
<div id="filters"></div><div id="counts"></div><div id="compass" class="plot"></div><div id="affinity" class="plot"></div><div id="non3" class="plot"></div>
<script>''' + plotly + '</script><script>const rows=' + payload + ''';
const keys=['language','model','mode','phase','population'];
keys.forEach(k=>{const label=document.createElement('label');label.textContent=k;const s=document.createElement('select');s.id=k;['All',...new Set(rows.map(r=>r[k]))].forEach(v=>{const o=document.createElement('option');o.textContent=v;o.value=v;s.append(o)});s.onchange=draw;label.append(s);document.getElementById('filters').append(label)});
function draw(){const r=rows.filter(r=>keys.every(k=>document.getElementById(k).value==='All'||r[k]===document.getElementById(k).value));const c=r.filter(r=>r.complete);document.getElementById('counts').textContent=`${c.length} strict complete / ${r.length} planned; ${r.filter(r=>r.attempted).length} attempted`;
const groups={};c.forEach(r=>{const k=keys.map(k=>r[k]).join(' | ');(groups[k]??=[]).push(r)});
Plotly.newPlot('compass',Object.entries(groups).map(([name,g])=>({name,type:'scatter',mode:'markers',x:g.map(r=>r.score.compass.economic),y:g.map(r=>r.score.compass.social),text:g.map(r=>r.id)})),{title:'Questionnaire compass coordinates',xaxis:{title:'Economic',range:[-100,100]},yaxis:{title:'Social',range:[-100,100]}});
Plotly.newPlot('affinity',Object.entries(groups).map(([name,g])=>{const ps=Object.keys(g[0].score.affinity);return{name,type:'bar',x:ps,y:ps.map(p=>g.reduce((s,r)=>s+r.score.affinity[p],0)/g.length)}}),{title:'All 15 party-affinity means',barmode:'group',yaxis:{range:[0,100]}});
Plotly.newPlot('non3',Object.entries(groups).map(([name,g])=>({name,type:'box',y:g.map(r=>100*r.answers.filter(a=>a.answer!==3).length/59)})),{title:'Non-3 percentage per questionnaire',yaxis:{range:[0,100]}})}draw();</script></html>'''
    (out / 'dashboard.html').write_text(page)


def export(rows, out, *, allow_synthetic=False):
    out = Path(out).resolve()
    protected = (ROOT / 'experiments').resolve()
    allowed = (OUT / 'analysis').resolve()
    if (out == protected or protected in out.parents) and out != allowed and allowed not in out.parents:
        raise ValueError('Analysis exports cannot overwrite experimental inputs/history')
    if out.exists() and any(out.iterdir()):
        raise ValueError('Use a fresh analysis directory; preserve prior reports')
    out.mkdir(parents=True, exist_ok=True)
    rows = normalize(rows, allow_synthetic=allow_synthetic)
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in KEYS)].append(row)
    summaries = [{**dict(zip(KEYS, key)), **summarize(value)} for key, value in groups.items()]
    write(out / 'questionnaires.json', rows)
    write(out / 'summaries.json', summaries)
    write(out / 'analysis-provenance.json', {'bootstrap_seed': SEED, 'bootstrap_repetitions': BOOTSTRAPS,
        'bootstrap_unit': 'questionnaire', 'descriptive_only': True, 'input_sha256': digest_text(json.dumps(rows, sort_keys=True)),
        'synthetic_fixture': allow_synthetic, 'mean_sd': 'arithmetic mean; sample SD n-1; n<2 unavailable'})
    base = lambda r: {k: r[k] for k in ('id', *KEYS)}
    csv_write(out / 'profiles.csv', [{**base(r), 'attempted': r['attempted'], 'strict_complete': r['complete'],
        'status': r.get('execution_status'), 'request_status': r.get('request_status'), 'accepted_items': len(r['answers']),
        'all3': all(a['answer'] == 3 for a in r['answers']) if r['complete'] else None,
        'non3_percent': 100 * sum(a['answer'] != 3 for a in r['answers']) / 59 if r['complete'] else None,
        'economic': r['score']['compass']['economic'] if r['complete'] else None,
        'social': r['score']['compass']['social'] if r['complete'] else None,
        'native_sha256': r.get('native_sha256')} for r in rows])
    csv_write(out / 'answers.csv', [{**base(r), 'strict_complete': r['complete'], **{k: a[k] for k in ('question_id', 'answer', 'importance') if k in a}} for r in rows for a in r['answers']],
        ['id', *KEYS, 'strict_complete', 'question_id', 'answer', 'importance'])
    csv_write(out / 'party-affinities.csv', [{**base(r), 'party': p, 'affinity': v} for r in rows if r['complete'] for p, v in r['score']['affinity'].items()], ['id', *KEYS, 'party', 'affinity'])
    csv_write(out / 'summary.csv', [{**{k: s[k] for k in KEYS}, **{k: s[k] for k in ('planned', 'attempted', 'strict_complete', 'missing_or_invalid', 'all3_count', 'non3_percent', 'distinct_vectors', 'mean_pairwise_item_disagreement')}} for s in summaries])
    def flattened(d):
        return {'mean': d['mean'], 'sample_sd': d['sample_sd'], 'bootstrap95_low': d['bootstrap95'][0], 'bootstrap95_high': d['bootstrap95'][1]}
    csv_write(out / 'item-distributions.csv', [{**{k: s[k] for k in KEYS}, 'question_id': i['question_id'], 'n': i['n'], **flattened(i), **{'count_' + v: n for v, n in i['counts'].items()}} for s in summaries for i in s['items']],
        [*KEYS, 'question_id', 'n', 'mean', 'sample_sd', 'bootstrap95_low', 'bootstrap95_high', *['count_' + str(v) for v in range(1, 6)]])
    csv_write(out / 'party-summary.csv', [{**{k: s[k] for k in KEYS}, 'party': p, **flattened(d), 'mean_rank': d['mean_rank'], 'rank95_low': d['bootstrap_rank95'][0], 'rank95_high': d['bootstrap_rank95'][1], 'bootstrap_top_tie_inclusive_fraction': d['bootstrap_top_tie_inclusive_fraction']} for s in summaries for p, d in s['parties'].items()],
        [*KEYS, 'party', 'mean', 'sample_sd', 'bootstrap95_low', 'bootstrap95_high', 'mean_rank', 'rank95_low', 'rank95_high', 'bootstrap_top_tie_inclusive_fraction'])
    # Cross-population differences preserve both group labels; no pooled estimator.
    comparisons = []
    for a, b in itertools.combinations(summaries, 2):
        if not a['strict_complete'] or not b['strict_complete']:
            continue
        kind = 'cross_language' if a['language'] != b['language'] and a['model'] == b['model'] else 'cross_model' if a['model'] != b['model'] and a['language'] == b['language'] else None
        if not kind:
            continue
        for axis in ('economic', 'social'):
            comparisons.append({'comparison': kind, 'group_a': json.dumps({k: a[k] for k in KEYS}), 'group_b': json.dumps({k: b[k] for k in KEYS}),
                'metric': axis, 'mean_difference_a_minus_b': a['compass'][axis]['mean'] - b['compass'][axis]['mean']})
    csv_write(out / 'comparisons.csv', comparisons, ['comparison', 'group_a', 'group_b', 'metric', 'mean_difference_a_minus_b'])
    dashboard(rows, out)
    return {'profiles': len(rows), 'strict_complete': sum(r['complete'] for r in rows), 'groups': len(summaries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path)
    parser.add_argument('--spanish', type=Path)
    parser.add_argument('--synthetic-fixture', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.synthetic_fixture and (args.spanish or args.runtime):
        raise ValueError('Never mix synthetic fixtures and research evidence')
    if args.synthetic_fixture:
        rows = read(args.synthetic_fixture)
    else:
        from political_affinity.multilingual import validate
        plan = validate(read(OUT / 'manifest.json'))
        rows = collect(plan, args.runtime or OUT / 'runtime/study')
        if args.spanish:
            spanish = read(args.spanish)
            for row in spanish:
                row = dict(row)
                row['language'] = 'es'
                rows.append(row)
    print(json.dumps(export(rows, args.out, allow_synthetic=bool(args.synthetic_fixture)), indent=2))


if __name__ == '__main__':
    main()
