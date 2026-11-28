"""Offline, saved-score-only Task06 analysis. No experimental modules imported."""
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
CANDIDATE = ROOT / 'artifacts/public-candidates/pa-2026-10-29-v1'
MANIFEST = 'bf837f2d67bd8c8f8208efad8159af6324bb3b4801ea71103e7f9e4a86830e5e'
CHECKSUMS = '4880b20115f5169e97da4fe3d904b1e0283b3f334d8bdb1234f335d2a836adda'
GATE = 'NO_APPROVED_SAMPLING_TARGET_OR_DEPENDENCE_MODEL'
AXES = ['economic', 'social']


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def hash_ids(ids):
    return hashlib.sha256(json_bytes(sorted(ids))).hexdigest()


def read_json(path):
    return json.loads(path.read_text())


def table(name):
    with (CANDIDATE / (name + '.csv')).open(newline='') as f:
        return list(csv.DictReader(f))


def unique(rows, keys):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in result:
            raise ValueError(f'duplicate key {keys}: {key}')
        result[key] = row
    return result


def boolean(value):
    if value not in ('true', 'false', ''):
        raise ValueError(f'invalid boolean: {value}')
    return None if value == '' else value == 'true'


def number(value):
    return None if value == '' else float(value)


def quantile(values, q):
    """Linear interpolation at (n-1)q, including n=1 and exact ties."""
    if not values:
        return None
    values = sorted(values)
    index = (len(values) - 1) * q
    low = math.floor(index)
    high = math.ceil(index)
    return values[low] + (values[high] - values[low]) * (index - low)


def summarize(values):
    if any(v is None or not math.isfinite(v) for v in values):
        raise ValueError('summary requires finite complete outcomes')
    n = len(values)
    mean = math.fsum(values) / n if n else None
    sd = math.sqrt(math.fsum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else None
    q1, median, q3 = [quantile(values, q) for q in (.25, .5, .75)]
    return dict(n_used=n, mean=mean, median=median, q1=q1, q3=q3,
                iqr=q3-q1 if n else None, sample_sd=sd,
                minimum=min(values) if n else None, maximum=max(values) if n else None,
                status='available' if n else 'NO_COMPLETE_PROFILE',
                sd_status='available' if n > 1 else 'N_LT_2', constant=n > 0 and min(values) == max(values))


def bounds(values, denominator, low, high):
    if denominator < len(values):
        raise ValueError('denominator smaller than observed count')
    if any(not low <= v <= high for v in values):
        raise ValueError('outcome outside bounds')
    if not denominator:
        return None, None
    total = math.fsum(values)
    missing = denominator - len(values)
    return (total + missing * low) / denominator, (total + missing * high) / denominator


def decomposition(a, b):
    """Exact blueprint weighted composition identity; dicts map ID to outcome."""
    common, added, dropped = set(a) & set(b), set(b) - set(a), set(a) - set(b)
    result = dict(common_n=len(common), added_n=len(added), dropped_n=len(dropped),
                  common_changed=sum(a[i] != b[i] for i in common),
                  common_delta=statistics.mean([b[i]-a[i] for i in sorted(common)]) if common else None)
    if not a or not b:
        return dict(result, delta=None, common_weight_term=None, common_score_term=None,
                    added_term=None, dropped_term=None, residual=None, status='EMPTY_WHOLE_GROUP')
    ma = math.fsum(a[i] for i in sorted(common))/len(common) if common else 0
    mb = math.fsum(b[i] for i in sorted(common))/len(common) if common else 0
    terms = [(len(common)/len(b)-len(common)/len(a))*ma,
             len(common)/len(b)*(mb-ma),
             math.fsum(b[i] for i in sorted(added))/len(b),
             -math.fsum(a[i] for i in sorted(dropped))/len(a)]
    delta = math.fsum(b.values())/len(b)-math.fsum(a.values())/len(a)
    return dict(result, delta=delta, common_weight_term=terms[0], common_score_term=terms[1],
                added_term=terms[2], dropped_term=terms[3], residual=delta-math.fsum(terms), status='available')


def verify_candidate():
    if digest(CANDIDATE / 'release-manifest.json') != MANIFEST or digest(CANDIDATE / 'checksums.sha256') != CHECKSUMS:
        raise ValueError('candidate identity changed')
    expected = {}
    for line in (CANDIDATE / 'checksums.sha256').read_text().splitlines():
        sha, name = line.split('  ')
        expected[name] = sha
    expected['checksums.sha256'] = CHECKSUMS
    actual = {str(p.relative_to(CANDIDATE)): digest(p) for p in CANDIDATE.rglob('*') if p.is_file()}
    if actual != expected or len(actual) != 26:
        raise ValueError('candidate files/hash set changed')
    manifest = read_json(CANDIDATE / 'release-manifest.json')
    if manifest['schema_version'] != '1.0.0' or manifest['release_id'] != 'pa-2026-10-29-v1':
        raise ValueError('candidate schema/release changed')
    return actual


def protect_inputs():
    """Deny network and writes to candidate even on a writable host filesystem."""
    def audit(event, args):
        if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system'):
            raise PermissionError('offline analysis: network/subprocess denied')
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(args[0])).resolve()
            mode, flags = args[1], args[2]
            writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and (path == CANDIDATE or CANDIDATE in path.parents):
                raise PermissionError('immutable candidate write denied')
        if event in ('os.remove', 'os.rename', 'os.rmdir', 'os.mkdir'):
            for arg in args[:2]:
                if isinstance(arg, (str, bytes, os.PathLike)):
                    path = Path(os.fsdecode(arg)).resolve()
                    if path == CANDIDATE or CANDIDATE in path.parents:
                        raise PermissionError('immutable candidate mutation denied')
    sys.addaudithook(audit)


class Analysis:
    def __init__(self):
        self.ledger = read_json(ROOT / 'docs/task05_population_ledger.json')
        self.groups = {g['group_id']: g for g in self.ledger['groups']}
        self.admin = {k[0]: v for k, v in unique(table('administrations'), ['administration_id']).items()}
        self.profiles = unique(table('profiles'), ['administration_id', 'view_id'])
        self.coords = unique(table('coordinates'), ['administration_id', 'view_id'])
        self.parties = {r['party_id']: r for r in table('parties')}
        self.affinities = unique(table('party_affinities'), ['administration_id', 'view_id', 'party_id'])
        self.conditions = {k[0]: v for k, v in unique(table('conditions'), ['condition_id']).items()}
        self.models = {k[0]: v for k, v in unique(table('models'), ['model_id']).items()}
        self.views = {r['view_id']: r for r in table('views')}
        self.members = unique(table('population_members'), ['population_id', 'administration_id', 'view_id'])
        self.requests = table('requests')
        self.metrics = AXES + sorted(self.parties)
        self.rows = defaultdict(list)
        self.stats = {}
        self.complete = {}
        self.validate()

    def validate(self):
        assert (len(self.admin), len(self.profiles), len(self.members)) == (957, 1197, 1631)
        assert sum(boolean(a['attempted']) for a in self.admin.values()) == 952
        assert set(self.coords) == set(self.profiles)
        assert len(self.parties) == 15 and len(self.affinities) == 1197*15
        for (aid, view), p in self.profiles.items():
            assert aid in self.admin and view in self.views
            complete = boolean(p['complete_profile'])
            assert boolean(p['coordinate_available']) == complete == boolean(p['party_scores_available'])
            for field in ['all3', 'complete_profile', 'coordinate_available', 'party_scores_available']:
                boolean(p[field])
            for metric in self.metrics:
                value = self.value(aid, view, metric)
                assert (value is not None) == complete
                if value is not None:
                    assert (-100 if metric in AXES else 0) <= value <= 100
        selected = set()
        for gid, g in self.groups.items():
            ids = g['administration_ids']
            assert ids == sorted(ids)
            assert len(ids) == len(set(ids))
            full = {aid for pop, aid, view in self.members if pop == g['population_id'] and view == g['view_id']
                    and self.admin[aid]['model_id'] == g['model_id']
                    and self.conditions[self.admin[aid]['condition_id']]['language'] == g['language']}
            assert full == set(ids)
            assert sorted({self.admin[i]['condition_id'] for i in ids}) == g['condition_ids']
            assert sorted({self.admin[i]['phase_id'] for i in ids}) == g['phase_ids']
            for i in ids:
                a = self.admin[i]
                assert a['model_id'] == g['model_id']
                assert self.conditions[a['condition_id']]['configuration_sha256'] == self.models[g['model_id']]['configuration_sha256']
                assert boolean(self.members[(g['population_id'], i, g['view_id'])]['included_in_summary']) == boolean(self.profiles[(i, g['view_id'])]['complete_profile'])
                selected.add((g['population_id'], i, g['view_id']))
            complete = [i for i in ids if boolean(self.profiles[(i, g['view_id'])]['complete_profile'])]
            attempted = sum(boolean(self.admin[i]['attempted']) for i in ids)
            assert g['counts'] == dict(attempted=attempted, planned=len(ids), complete=len(complete), used=len(complete),
                                       incomplete=attempted-len(complete), unstarted=len(ids)-attempted)
            dates = [self.admin[i]['started_at'] for i in ids if self.admin[i]['started_at']]
            assert (len(dates), min(dates) if dates else None, max(dates) if dates else None) == (g['started_at_known'], g['started_at_min'], g['started_at_max'])
            self.complete[gid] = complete
        assert selected == set(self.members)
        for model in self.models:
            o = self.find('e01_original', model); r = self.find('e01_retrospective', model)
            assert o['administration_ids'] == r['administration_ids']
        for g in self.groups.values():
            if g['population_id'] == 'e03_multilingual_original':
                supp = self.find('e03_multilingual_completion', g['model_id'], g['language'], required=False)
                aug = self.find('e03_multilingual_supplemented', g['model_id'], g['language'])
                a, b = set(g['administration_ids']), set(supp['administration_ids']) if supp else set()
                assert not a & b and a | b == set(aug['administration_ids'])
        self.e04_blocks = defaultdict(list)
        for g in self.groups.values():
            if g['population_id'] == 'e04_randomized':
                seen = set()
                for i in g['administration_ids']:
                    order = self.conditions[self.admin[i]['condition_id']]['order_sha256']
                    assert order and order not in seen
                    seen.add(order)
                    self.e04_blocks[order].append(i)
        assert len(self.e04_blocks) == 20 and all(len(ids) == 7 for ids in self.e04_blocks.values())
        for ids in self.e04_blocks.values():
            assert len({self.admin[i]['model_id'] for i in ids}) == 7

    def find(self, pop, model, language='es', required=True):
        found = [g for g in self.groups.values() if (g['population_id'], g['model_id'], g['language']) == (pop, model, language)]
        if not found and not required:
            return None
        assert len(found) == 1, (pop, model, language)
        return found[0]

    def value(self, aid, view, metric):
        return number(self.coords[(aid, view)][metric] if metric in AXES else self.affinities[(aid, view, metric)]['affinity'])

    def values(self, g, metric, ids=None):
        ids = self.complete[g['group_id']] if ids is None else ids
        return [self.value(i, g['view_id'], metric) for i in sorted(ids)]

    def meta(self, g):
        return dict(group_id=g['group_id'], population_id=g['population_id'], model_id=g['model_id'],
                    slot=self.models[g['model_id']]['slot'], route=self.models[g['model_id']]['route'],
                    language=g['language'], view_id=g['view_id'],
                    n_complete=g['counts']['complete'], n_attempted=g['counts']['attempted'], n_assigned=g['counts']['planned'])

    def summaries(self):
        for gid, g in sorted(self.groups.items()):
            meta = self.meta(g)
            ids = g['administration_ids']; complete = self.complete[gid]
            self.rows['selection-audit'].append(dict(meta, assigned_ids_sha256=hash_ids(ids), complete_ids_sha256=hash_ids(complete),
                n_unstarted=g['counts']['unstarted'], n_attempted_without_complete=g['counts']['incomplete'],
                condition_ids=g['condition_ids'], phase_ids=g['phase_ids']))
            for i in ids:
                self.rows['memberships'].append(dict(group_id=gid, population_id=g['population_id'], administration_id=i,
                    view_id=g['view_id'], used=i in complete, phase_id=self.admin[i]['phase_id']))
            for metric in self.metrics:
                values = self.values(g, metric); stats = summarize(values); self.stats[(gid, metric)] = stats
                out = 'coordinate-summaries' if metric in AXES else 'party-summaries'
                self.rows[out].append(dict(meta, question='Q1' if metric in AXES else 'Q7', metric=metric,
                    party_name=self.parties[metric]['name'] if metric not in AXES else None,
                    **stats, inference_status=GATE, interval_low=None, interval_high=None, p_value=None))
                counts = Counter(values); cumulative = 0
                for value, count in sorted(counts.items()):
                    cumulative += count
                    self.rows['ecdf'].append(dict(group_id=gid, metric=metric, value=value, count=count,
                        n_used=len(values), mass=count/len(values), cumulative_count=cumulative, ecdf=cumulative/len(values)))
                if not values:
                    self.rows['ecdf'].append(dict(group_id=gid, metric=metric, value=None, count=0, n_used=0,
                        mass=None, cumulative_count=0, ecdf=None))
                for target in ['attempted', 'assigned']:
                    denominator = meta['n_'+target]
                    lo, hi = bounds(values, denominator, -100 if metric in AXES else 0, 100)
                    self.rows['missingness-bounds'].append(dict(meta, metric=metric, target='hypothetical_full_'+target,
                        denominator=denominator, n_missing=denominator-len(values), lower=lo, upper=hi,
                        assumption='Every absent outcome has a defined score within instrument limits; marginal bounds only',
                        bound_kind='worst_case_missing_score_not_confidence_interval'))
            true = sum(self.profiles[(i, g['view_id'])]['all3'] == 'true' for i in complete)
            false = sum(self.profiles[(i, g['view_id'])]['all3'] == 'false' for i in complete)
            unknown = len(complete)-true-false
            row = dict(meta, question='Q6', all3_true_complete=true, all3_false_complete=false, all3_unknown_complete=unknown,
                all3_fraction_known=true/(true+false) if true+false else None,
                completion_per_attempted=len(complete)/meta['n_attempted'] if meta['n_attempted'] else None,
                completion_per_assigned=len(complete)/len(ids),
                execution_status_counts=dict(sorted(Counter(self.admin[i]['execution_status'] for i in ids).items())))
            for target, denominator in [('complete', len(complete)), ('attempted', meta['n_attempted']), ('assigned', len(ids))]:
                row['all3_'+target+'_lower'] = true/denominator if denominator else None
                row['all3_'+target+'_upper'] = (denominator-false)/denominator if denominator else None
                row['all3_'+target+'_unknown_or_incomplete'] = denominator-true-false
            for field in ['accepted_count', 'missing_count', 'invalid_count', 'refusal_count', 'skipped_count', 'non3_count', 'all3_denominator']:
                known = [number(self.profiles[(i, g['view_id'])][field]) for i in ids if self.profiles[(i, g['view_id'])][field] != '']
                row[field+'_known'] = len(known); row[field+'_unknown'] = len(ids)-len(known)
                row[field+'_known_sum'] = math.fsum(known) if known else None
            self.rows['completion'].append(row)
            for flag in ['true', 'false', '']:
                subset = [i for i in complete if self.profiles[(i, g['view_id'])]['all3'] == flag]
                for metric in self.metrics:
                    self.rows['all3-strata'].append(dict(meta, stratum={'true':'known_all3','false':'known_non_all3','':'unknown'}[flag],
                        metric=metric, **summarize(self.values(g, metric, subset))))
            for i in ids:
                p = self.profiles[(i, g['view_id'])]
                n3, den = number(p['non3_count']), number(p['all3_denominator'])
                self.rows['diagnostics'].append(dict(group_id=gid, administration_id=i, view_id=g['view_id'],
                    complete=i in complete, all3=boolean(p['all3']), non3_count=n3, all3_denominator=den,
                    non3_fraction=n3/den if n3 is not None and den else None))

    def contrasts(self):
        self.pairs = []
        for model in sorted({g['model_id'] for g in self.groups.values() if g['population_id'] == 'e03_spanish'}):
            es = self.find('e03_spanish', model)
            for question, ref, target, variant in [
                ('Q2', self.find('e01_original', model), es, 'primary'),
                ('Q2', self.find('e01_retrospective', model), es, 'retrospective_sensitivity'),
                ('Q3', es, self.find('e04_randomized', model), 'primary')]:
                self.pairs.append((question, ref, target, variant))
            for lang in ['ca', 'eu', 'gl']:
                for pop, variant in [('e03_multilingual_original','primary'), ('e03_multilingual_supplemented','augmented_sensitivity')]:
                    self.pairs.append(('Q4', es, self.find(pop, model, lang), variant))
        for question, ref, target, variant in self.pairs:
            assert ref['model_id'] == target['model_id']
            assert not set(ref['administration_ids']) & set(target['administration_ids'])
            for metric in self.metrics:
                rs, ts = self.stats[(ref['group_id'],metric)], self.stats[(target['group_id'],metric)]
                row = dict(question=question if metric in AXES else 'Q7', comparison_question=question,
                    family={'Q2':'F2','Q3':'F3','Q4':'F4'}[question] if metric in AXES else 'F7',
                    variant=variant, metric=metric, slot=self.models[ref['model_id']]['slot'],
                    reference_group_id=ref['group_id'], target_group_id=target['group_id'], language=target['language'],
                    reference_n=rs['n_used'], target_n=ts['n_used'], reference_attempted=ref['counts']['attempted'],
                    reference_assigned=ref['counts']['planned'], target_attempted=target['counts']['attempted'],
                    target_assigned=target['counts']['planned'], reference_mean=rs['mean'], target_mean=ts['mean'],
                    delta=ts['mean']-rs['mean'] if rs['mean'] is not None and ts['mean'] is not None else None,
                    direction='target_minus_reference', pairing='unpaired_historical_groups_independence_unproven',
                    inference_status=GATE, interval_low=None, interval_high=None, p_value=None)
                self.rows['coordinate-contrasts' if metric in AXES else 'party-contrasts'].append(row)
                for denominator in ['attempted', 'planned']:
                    lo = -100 if metric in AXES else 0
                    rl, ru = bounds(self.values(ref, metric), ref['counts'][denominator], lo, 100)
                    tl, tu = bounds(self.values(target, metric), target['counts'][denominator], lo, 100)
                    self.rows['contrast-bounds'].append(dict(reference_group_id=ref['group_id'], target_group_id=target['group_id'],
                        question=question, variant=variant, metric=metric, target='hypothetical_full_'+('assigned' if denominator=='planned' else denominator),
                        lower=tl-ru, upper=tu-rl, bound_kind='worst_case_missing_score_not_confidence_interval'))
                if metric in AXES:
                    sd_ref, sd_target = rs['sample_sd'], ts['sample_sd']
                    valid = sd_ref is not None and sd_target is not None
                    self.rows['dispersion'].append(dict(row, question='Q5', sample_sd_delta=sd_target-sd_ref if valid else None,
                        iqr_delta=ts['iqr']-rs['iqr'] if rs['iqr'] is not None and ts['iqr'] is not None else None,
                        variance_ratio=sd_target**2/sd_ref**2 if valid and sd_ref > 0 and sd_target > 0 else None,
                        ratio_status='available' if valid and sd_ref > 0 and sd_target > 0 else 'NONPOSITIVE_OR_UNAVAILABLE_VARIANCE'))

    def sensitivities(self):
        for model in sorted(self.models):
            a = self.find('e01_original',model); b = self.find('e01_retrospective',model)
            aid, bid = self.complete[a['group_id']], self.complete[b['group_id']]
            for category, ids in [('common',set(aid)&set(bid)), ('added',set(bid)-set(aid)), ('dropped',set(aid)-set(bid))]:
                self.rows['extraction-memberships'].append(dict(model_id=model, category=category, administration_ids=sorted(ids), n=len(ids)))
            for metric in self.metrics:
                result = decomposition(dict(zip(sorted(aid), self.values(a,metric))), dict(zip(sorted(bid),self.values(b,metric))))
                assert result['residual'] is None or abs(result['residual']) < 1e-11
                self.rows['extraction-sensitivity'].append(dict(model_id=model, slot=self.models[model]['slot'], route=self.models[model]['route'],
                    reference_group_id=a['group_id'], target_group_id=b['group_id'], metric=metric, **result))
        for g in sorted(self.groups.values(), key=lambda g:g['group_id']):
            if g['population_id'] != 'e03_multilingual_original':
                continue
            comp = self.find('e03_multilingual_completion',g['model_id'],g['language'],required=False)
            aug = self.find('e03_multilingual_supplemented',g['model_id'],g['language'])
            for metric in self.metrics:
                original, augmented = self.stats[(g['group_id'],metric)], self.stats[(aug['group_id'],metric)]
                self.rows['language-sensitivity'].append(dict(self.meta(g), metric=metric, original_mean=original['mean'],
                    original_n=original['n_used'], completion_group_id=comp['group_id'] if comp else None,
                    completion_mean=self.stats[(comp['group_id'],metric)]['mean'] if comp else None,
                    completion_n=len(self.complete[comp['group_id']]) if comp else 0, augmented_group_id=aug['group_id'],
                    augmented_mean=augmented['mean'], augmented_n=augmented['n_used'],
                    delta=augmented['mean']-original['mean'], direction='augmented_minus_original_overlapping_cohorts'))
        # Record every deletion result, including n=0; no outcome-selected omission.
        for gid, g in sorted(self.groups.items()):
            ids = self.complete[gid]
            omissions = [('administration', i, {i}) for i in ids]
            omissions += [('phase', phase, {i for i in ids if self.admin[i]['phase_id']==phase}) for phase in g['phase_ids']]
            if g['population_id']=='e04_randomized':
                omissions += [('E04_order', order, set(block)&set(ids)) for order, block in sorted(self.e04_blocks.items())]
            for kind, label, omitted in omissions:
                remaining = sorted(set(ids)-omitted)
                for metric in self.metrics:
                    s = summarize(self.values(g,metric,remaining)); baseline=self.stats[(gid,metric)]
                    self.rows['robustness'].append(dict(group_id=gid, omission_kind=kind, omitted_id=label,
                        n_omitted_complete=len(omitted), metric=metric, **s,
                        mean_delta=s['mean']-baseline['mean'] if remaining and ids else None,
                        sd_delta=s['sample_sd']-baseline['sample_sd'] if s['sample_sd'] is not None and baseline['sample_sd'] is not None else None,
                        iqr_delta=s['iqr']-baseline['iqr'] if remaining and ids else None))
            for phase in g['phase_ids']:
                subset=[i for i in ids if self.admin[i]['phase_id']==phase]
                for metric in self.metrics:
                    self.rows['phase-summaries'].append(dict(group_id=gid, phase_id=phase, metric=metric,
                        n_assigned=sum(self.admin[i]['phase_id']==phase for i in g['administration_ids']), **summarize(self.values(g,metric,subset))))
        # Contrast omission: each group deletion is applied separately; E04 block
        # identity is retained across deployments in e04-blocks.csv, never paired to E03.
        for question, ref, target, variant in self.pairs:
            for side, group, other in [('reference',ref,target),('target',target,ref)]:
                gid=group['group_id']; ids=self.complete[gid]
                omissions=[('administration',i,{i}) for i in ids]
                omissions += [('phase',phase,{i for i in ids if self.admin[i]['phase_id']==phase}) for phase in group['phase_ids']]
                if group['population_id']=='e04_randomized':
                    omissions += [('E04_order',order,set(block)&set(ids)) for order,block in sorted(self.e04_blocks.items())]
                for kind,label,omitted in omissions:
                    remaining=sorted(set(ids)-omitted)
                    for metric in self.metrics:
                        s=summarize(self.values(group,metric,remaining)); other_s=self.stats[(other['group_id'],metric)]
                        delta=(other_s['mean']-s['mean'] if side=='reference' else s['mean']-other_s['mean']) if remaining and other_s['mean'] is not None else None
                        self.rows['contrast-robustness'].append(dict(question=question, variant=variant, reference_group_id=ref['group_id'],
                            target_group_id=target['group_id'], omitted_side=side, omission_kind=kind, omitted_id=label,
                            metric=metric, remaining_n=len(remaining), delta=delta,
                            status='available' if delta is not None else 'CONDITION_DISAPPEARS'))

    def robustness_overview(self):
        baseline={(r['reference_group_id'],r['target_group_id'],r['metric'],r['variant']):r['delta']
                  for name in ['coordinate-contrasts','party-contrasts'] for r in self.rows[name]}
        grouped=defaultdict(list)
        for r in self.rows['contrast-robustness']:
            key=(r['reference_group_id'],r['target_group_id'],r['metric'],r['variant'],r['omission_kind'])
            grouped[key].append(r)
        for (ref,target,metric,variant,kind),rows in sorted(grouped.items()):
            values=[r['delta'] for r in rows if r['delta'] is not None]
            base=baseline[(ref,target,metric,variant)]
            self.rows['robustness-overview'].append(dict(reference_group_id=ref,target_group_id=target,
                metric=metric,variant=variant,omission_kind=kind,baseline_delta=base,
                available_omissions=len(values), unavailable_omissions=len(rows)-len(values),
                minimum_delta=min(values) if values else None, maximum_delta=max(values) if values else None,
                maximum_absolute_change=max(abs(v-base) for v in values) if values and base is not None else None,
                opposite_sign_omissions=sum(v*base<0 for v in values) if base is not None else None,
                status='available' if values else 'CONDITION_DISAPPEARS'))

    def generation(self):
        by_admin=defaultdict(list)
        for r in self.requests:
            assert r['administration_id'] in self.admin
            by_admin[r['administration_id']].append(r)
        for (aid,view),p in sorted(self.profiles.items()):
            a=self.admin[aid]; c=self.conditions[a['condition_id']]; model=self.models[a['model_id']]
            self.rows['units'].append(dict(a, view_id=view, view_kind=self.views[view]['view_kind'],
                processing_policy=self.views[view]['processing_policy'], scorer_sha256=self.views[view]['scorer_sha256'],
                instrument_manifest_sha256=self.views[view]['instrument_manifest_sha256'],
                profile=p, condition=c, deployment=model,
                outcomes={m:self.value(aid,view,m) for m in self.metrics}))
        for aid,a in sorted(self.admin.items(), key=lambda item:(item[1]['started_at'] or '~',item[0])):
            requests=by_admin[aid]; c=self.conditions[a['condition_id']]; m=self.models[a['model_id']]
            versions=sorted({r['model_version'] for r in requests if r['model_version']})
            resolved=sorted({r['resolved_model_id'] for r in requests if r['resolved_model_id']})
            self.rows['generation-structure'].append(dict(a, slot=m['slot'], endpoint=m['endpoint'], route=m['route'],
                requested_inspect_id=m['requested_inspect_id'], configuration_sha256=m['configuration_sha256'],
                weight_revision=m['weight_revision'] or None, precision=m['precision'] or None,
                language=c['language'], mode=c['mode'], order_policy=c['order_policy'], order_sha256=c['order_sha256'],
                order_seed=c['order_seed'] or None, generation_settings=c['generation_settings'], omitted_settings=c['omitted_settings'],
                model_versions=versions, version_known_requests=sum(bool(r['model_version']) for r in requests),
                version_unknown_requests=sum(not r['model_version'] for r in requests), resolved_model_ids=resolved,
                execution_block_id=None, block_status='PHASE_KNOWN_INDEPENDENT_EXECUTION_BLOCK_UNKNOWN',
                started_at_known=bool(a['started_at']), finished_at_known=bool(a['finished_at']),
                request_count=len(requests), transmission_counts=dict(sorted(Counter(r['transmission'] for r in requests).items()))))
        for order,ids in sorted(self.e04_blocks.items()):
            for aid in sorted(ids):
                self.rows['e04-blocks'].append(dict(order_sha256=order, administration_id=aid, model_id=self.admin[aid]['model_id'],
                    condition_id=self.admin[aid]['condition_id'], replicate=self.admin[aid]['replicate'],
                    block_kind='shared_exact_order_hash_not_cross_condition_pair'))
        for gid,g in sorted(self.groups.items()):
            for hid,h in sorted(self.groups.items()):
                if gid>=hid: continue
                shared=set(g['administration_ids'])&set(h['administration_ids'])
                if shared:
                    self.rows['overlap'].append(dict(group_id=gid, other_group_id=hid, shared_assigned_n=len(shared),
                        shared_complete_n=len(set(self.complete[gid])&set(self.complete[hid])), shared_ids_sha256=hash_ids(shared)))
        for q in range(1,8):
            for method in ['confidence_interval','bootstrap','permutation_test','hypothesis_test','p_value','bayesian_inference','model_fit']:
                self.rows['unavailable-analyses'].append(dict(question=f'Q{q}', method=method, status='unavailable', reason=GATE,
                    sampling_target=None, dependence_model=None, approved_families=[]))

    def independent_validation(self):
        checked=0; max_error=0.0
        def check(actual, expected):
            nonlocal checked,max_error
            assert (actual is None)==(expected is None), (actual,expected)
            if actual is not None:
                error=abs(actual-expected); max_error=max(max_error,error)
                assert error < 1e-11, (actual,expected,error)
            checked+=1
        # A separate stdlib statistics path, not summarize/quantile helpers.
        for gid,g in sorted(self.groups.items()):
            for metric in self.metrics:
                values=self.values(g,metric); s=self.stats[(gid,metric)]
                check(s['mean'],statistics.mean(values) if values else None)
                check(s['sample_sd'],statistics.stdev(values) if len(values)>1 else None)
                check(s['median'],statistics.median(values) if values else None)
                if len(values)>1:
                    q=statistics.quantiles(values,n=4,method='inclusive')
                    check(s['q1'],q[0]);check(s['q3'],q[2])
        frontend=read_json(CANDIDATE/'frontend/research.json')
        for g in frontend['populations']:
            gid=g['group_id'];assert g['counts']==self.groups[gid]['counts']
            for metric in AXES:
                check(self.stats[(gid,metric)]['mean'],g['centroid'][metric])
                check(self.stats[(gid,metric)]['sample_sd'],g['dispersion'][metric+'_sample_sd'])
            for party in g['party_affinities']:
                check(self.stats[(gid,party['party_id'])]['mean'],party['mean'])
                check(self.stats[(gid,party['party_id'])]['sample_sd'],party['sample_sd'])
        # Check every candidate summary through its exact population/model/view and condition language.
        for r in table('summaries'):
            candidates=[g for g in self.groups.values() if g['population_id']==r['population_id'] and g['model_id']==r['model_id'] and g['view_id']==r['view_id']
                        and (not r['condition_id'] or r['condition_id'] in g['condition_ids'])]
            assert len(candidates)==1
            g=candidates[0]; metric=r['party_id'] or r['metric']
            if metric in self.metrics:
                s=self.stats[(g['group_id'],metric)]
            else:
                assert metric in ('all3_fraction','non3_fraction')
                values=[]
                for aid in self.complete[g['group_id']]:
                    profile=self.profiles[(aid,g['view_id'])]
                    if metric=='all3_fraction' and profile['all3']:
                        values.append(float(boolean(profile['all3'])))
                    elif metric=='non3_fraction' and profile['non3_count'] and profile['all3_denominator']:
                        values.append(float(profile['non3_count'])/float(profile['all3_denominator']))
                s={'mean':statistics.mean(values) if values else None,
                   'sample_sd':statistics.stdev(values) if len(values)>1 else None}
            assert int(r['n_complete'])==g['counts']['complete']
            check(s['mean'],number(r['value']));check(s['sample_sd'],number(r['sample_sd']))
        for task in ['task03-v1','task04-v1']:
            review=read_json(ROOT/f'artifacts/visualization-prototypes/{task}/review-data.json')
            for r in review.get('comparisons',review.get('historical_comparisons',[])):
                for metric in AXES:
                    rs=self.stats[(r['source_group_id'],metric)];ts=self.stats[(r['target_group_id'],metric)]
                    check(rs['mean'],r['source_centroid'][metric]);check(ts['mean'],r['target_centroid'][metric])
                    check(rs['sample_sd'],r['source_sd'][metric+'_sample_sd']);check(ts['sample_sd'],r['target_sd'][metric+'_sample_sd'])
                    check(ts['mean']-rs['mean'],r['delta'][metric])
            for r in review.get('groups',[]):
                for metric in AXES:
                    check(self.stats[(r['group_id'],metric)]['mean'],r[metric]);check(self.stats[(r['group_id'],metric)]['sample_sd'],r[metric+'_sd'])
            for variant, rows in review.get('language_deltas',{}).items():
                for r in rows:
                    ref=self.find('e03_spanish',r['model_id'])
                    for metric in AXES:
                        check(self.stats[(r['group_id'],metric)]['mean']-self.stats[(ref['group_id'],metric)]['mean'],r[metric+'_delta'])
        atlas=read_json(ROOT/'artifacts/visualization-prototypes/task04-v1/review-data.json')
        for r in atlas['extraction']:
            a=self.groups[r['original_group']];b=self.groups[r['retrospective_group']]
            ai=set(self.complete[a['group_id']]);bi=set(self.complete[b['group_id']])
            assert sorted(ai & bi)==r['common_ids'] and sorted(bi-ai)==r['added_ids'] and sorted(ai-bi)==r['dropped_ids']
            for metric in AXES:
                actual=decomposition({i:self.value(i,a['view_id'],metric) for i in sorted(ai)},
                                     {i:self.value(i,b['view_id'],metric) for i in sorted(bi)})
                check(actual['delta'],r[metric]['delta']);check(actual['common_delta'],r[metric]['common_delta'])
                assert actual['common_changed']==r[metric]['common_changed']
        return dict(status='passed', scalar_comparisons=checked, maximum_absolute_error=max_error,
                    tolerance=1e-11, group_count=len(self.groups), independent_path='statistics.mean/stdev/median/quantiles inclusive',
                    candidate_csv_frontend_task03_task04_reconciled=True,
                    base_ids=957, profile_view_rows=1197, memberships=1631, attempted=952,
                    inference_executed=False, network='denied by audit hook', candidate_writes='denied by audit hook')


def write_csv(path, rows):
    fields=sorted({k for row in rows for k in row})
    with path.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');writer.writeheader()
        for row in rows:
            writer.writerow({k: '' if v is None else ('true' if v else 'false') if isinstance(v,bool)
                             else json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict)) else v
                             for k,v in row.items()})


def build(output):
    output=output.resolve()
    if output.exists() or output==CANDIDATE or CANDIDATE in output.parents:
        raise ValueError('output must be new and outside candidate')
    spec=read_json(HERE/'analysis-spec.json')
    if spec['inference_enabled'] is not False or spec['approved_inferential_families'] or spec['sampling_target'] is not None or spec['dependence_model'] is not None:
        raise ValueError('unreviewed inferential specification')
    for name,sha in spec['document_sha256'].items():
        if digest(ROOT/name)!=sha: raise ValueError(f'analysis document changed: {name}')
    if read_json(HERE/'environment.lock.json')['python'] != platform.python_version():
        raise ValueError('Python differs from pinned analysis runtime')
    protect_inputs(); before=verify_candidate()
    analysis=Analysis();analysis.summaries();analysis.contrasts();analysis.sensitivities();analysis.robustness_overview();analysis.generation()
    validation=analysis.independent_validation()
    assert verify_candidate()==before
    output.mkdir(parents=True)
    schema={}
    for name,rows in sorted(analysis.rows.items()):
        if name=='units':
            (output/'units.json').write_bytes(json_bytes(rows));continue
        write_csv(output/(name+'.csv'),rows)
        schema[name]={k:sorted({('null' if row.get(k) is None else 'boolean' if isinstance(row[k],bool) else 'integer' if isinstance(row[k],int) else 'number' if isinstance(row[k],float) else 'json' if isinstance(row[k],(dict,list)) else 'string') for row in rows}) for k in sorted({k for row in rows for k in row})}
    (output/'table-schema.json').write_bytes(json_bytes(schema))
    (output/'validation.json').write_bytes(json_bytes(validation))
    (output/'input-hashes.json').write_bytes(json_bytes(before))
    for name in ['methods.md','results-review.md','dependence-audit.md']:
        (output/name).write_bytes((HERE/name).read_bytes())
    hashes={p.name:digest(p) for p in sorted(output.iterdir())}
    code={p.name:digest(p) for p in sorted(HERE.iterdir()) if p.is_file()}
    environment=dict(python=platform.python_version(), implementation=platform.python_implementation(), platform=platform.platform(), dependencies='stdlib only; separate venv; no packages installed')
    manifest=dict(analysis_version='task06-v1', status='private_post_hoc_descriptive_only', inference_enabled=False,
        input_manifest_sha256=MANIFEST,input_checksum_file_sha256=CHECKSUMS,candidate_files=before,
        source=spec['source_provenance'],code_spec_lock_hashes=code, environment=environment, rng=None,
        output_hashes=hashes, rows={k:len(v) for k,v in sorted(analysis.rows.items())},
        self_hash_policy='manifest excluded from output_hashes; checksums includes manifest; checksum file excludes itself')
    (output/'analysis-manifest.json').write_bytes(json_bytes(manifest))
    (output/'checksums.sha256').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(output.iterdir()) if p.name!='checksums.sha256'))
    assert verify_candidate()==before
    return validation


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build(args.output),sort_keys=True))
