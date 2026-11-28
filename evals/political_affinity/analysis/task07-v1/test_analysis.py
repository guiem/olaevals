import copy
import math
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import unittest

import build as b


def parts(a=(),n=(),u=()):
    return dict(all3=list(a),non_all3=list(n),unknown=list(u))


class MixtureTests(unittest.TestCase):
    def test_null_zero_and_singleton(self):
        self.assertIsNone(b.mixture(parts())['mean'])
        self.assertIsNone(b.mixture(parts([0]))['variance'])
        self.assertEqual(b.mixture(parts([0,0]))['variance'],0)
        self.assertIsNone(b.summary([])['mean'])
        self.assertEqual(b.summary([0,0,4,4])['median'],2)
        with self.assertRaises(ValueError):b.summary([None])

    def test_means_variances_and_unknowns(self):
        p=parts([0,0],[-10,-20],[5]);m=b.mixture(p)
        self.assertEqual(m['mean'],-5)
        self.assertAlmostEqual(m['variance'],statistics.variance([0,0,-10,-20,5]))
        self.assertAlmostEqual(m['within_variance']+m['between_variance'],m['variance'])
        self.assertEqual(m['parts']['unknown']['contribution'],1)
        self.assertEqual(m['parts']['unknown']['weight'],.2)

    def test_mixture_attribution_identity_and_reverse(self):
        a=b.mixture(parts([0,0],[-10,-20]));c=b.mixture(parts([0],[-15,-20,-25]))
        d=b.difference(a,c);reverse=b.difference(c,a)
        self.assertAlmostEqual(d['delta'],statistics.mean([0,-15,-20,-25])-statistics.mean([0,0,-10,-20]))
        self.assertAlmostEqual(d['residual'],0)
        for field in ['delta','prevalence_component','within_component','support_change_component']:
            self.assertAlmostEqual(d[field],-reverse[field])

    def test_no_absent_stratum_extrapolation(self):
        a=b.mixture(parts([0,0]));c=b.mixture(parts([0],[-20]))
        d=b.difference(a,c)
        self.assertIsNone(d['parts']['non_all3']['reference_mean'])
        self.assertIsNone(d['parts']['non_all3']['within_component'])
        self.assertEqual(d['support_change_component'],-10)
        self.assertAlmostEqual(d['residual'],0)
        self.assertIsNone(b.difference(a,b.mixture(parts()))['delta'])

    def test_nonzero_all3_party_mean_never_forced_zero(self):
        a=b.mixture(parts([47.8,47.2],[75]));c=b.mixture(parts([47.8],[70]))
        self.assertAlmostEqual(a['parts']['all3']['contribution'],95/3)
        self.assertAlmostEqual(b.difference(a,c)['residual'],0)

    def test_unknown_and_disjoint_support(self):
        d=b.difference(b.mixture(parts(u=[8])),b.mixture(parts(n=[10])))
        self.assertEqual(d['delta'],2)
        self.assertEqual(d['support_change_component'],2)
        self.assertAlmostEqual(d['residual'],0)


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=b.Analysis();cls.a.all_groups();cls.a.comparisons();cls.a.patterns()

    def test_all_selections_distributions_and_denominators(self):
        self.assertEqual(len(self.a.groups),89)
        self.assertGreater(self.a.validation_checks,40000)
        self.assertEqual(sum(r['unknown_complete'] for r in self.a.tables['all3-prevalence']),0)
        for row in self.a.tables['all3-prevalence']:
            self.assertEqual(row['n_complete'],row['all3']+row['non_all3']+row['unknown_complete'])
            self.assertLessEqual(row['n_complete'],row['n_attempted'])
            self.assertLessEqual(row['n_attempted'],row['n_assigned'])
            self.assertLessEqual(row['assigned_prevalence_lower'],row['assigned_prevalence_upper'])
        self.assertTrue(any(r['n_complete']==0 and r['fraction_complete'] is None for r in self.a.tables['all3-prevalence']))

    def test_deduplicated_patterns_two_vectors_one_exception(self):
        p=self.a.tables['all3-score-patterns']
        self.assertEqual(len(p),2)
        self.assertEqual(sorted(x['unique_administration_count'] for x in p),[1,395])
        self.assertTrue(all(x['outcomes']['economic']==x['outcomes']['social']==0 for x in p))
        self.assertEqual({x['outcomes']['psoe'] for x in p},{47.2,47.8})

    def test_all_contrast_identities_and_empty_group(self):
        rows=self.a.tables['contrast-mixture']
        self.assertEqual(len(rows),1649)
        self.assertEqual(sum(r['delta'] is None for r in rows),17)
        for row in rows:
            self.assertTrue(row['residual'] is None or abs(row['residual'])<1e-11)

    def test_sonnet_order_and_language_not_all3_mixture(self):
        for question,lang in [('Q3','es'),('Q4','eu')]:
            for r in self.a.tables['contrast-mixture']:
                g=self.a.group_records[r['target_group_id']]
                if (r['question'],r['variant'],g['deployment']['slot'],g['language'])==(question,'primary','sonnet55',lang):
                    self.assertEqual(r['prevalence_component'],0)
                    self.assertEqual(r['support_change_component'],0)
                    self.assertAlmostEqual(r['delta'],r['within_component'])

    def test_ecdf_retains_ties_and_empty_strata(self):
        grouped={}
        for r in self.a.tables['stratum-ecdf']:
            grouped.setdefault((r['group_id'],r['metric'],r['stratum']),[]).append(r)
        for group in grouped.values():
            if group[0]['n']:
                self.assertEqual(group[-1]['ecdf'],1)
                self.assertEqual(sum(r['count'] for r in group),group[0]['n'])
            else:self.assertIsNone(group[0]['ecdf'])

    def test_editorial_selections_and_game_answers(self):
        self.a.editorial_evidence()
        spec=b.read_json(b.HERE/'spec.json')
        self.assertEqual(len(spec['claim_groups']),12)
        self.assertEqual(len(spec['game_groups']),8)
        self.assertEqual(len(self.a.tables['editorial-evidence']),20)
        def selected(game,pop,slot=None,lang=None):
            found=[self.a.group_records[gid] for gid in spec['game_groups'][game] if self.a.groups[gid]['population_id']==pop
                   and (slot is None or self.a.group_records[gid]['deployment']['slot']==slot)
                   and (lang is None or self.a.groups[gid]['language']==lang)]
            self.assertEqual(len(found),1)
            return found[0]['group_id']
        gid=selected('G07-01','e01_original','gpt6_sol')
        self.assertAlmostEqual(self.a.mixtures[gid,'economic']['mean'],-2.25)
        self.assertEqual(len(self.a.members[gid]['all3']),19)
        gid=selected('G07-02','e03_spanish')
        self.assertEqual(self.a.mixtures[gid,'economic']['mean'],0)
        self.assertEqual(len(self.a.members[gid]['all3']),20)
        a=selected('G07-03','e03_spanish');c=selected('G07-03','e04_randomized')
        self.assertGreater(self.a.mixtures[c,'economic']['variance'],self.a.mixtures[a,'economic']['variance'])
        gid=selected('G07-04','e03_multilingual_original',lang='eu')
        self.assertEqual(self.a.mixtures[gid,'economic']['mean'],-55.875)
        for pop,expected in [('e03_multilingual_original',(406,420)),('e03_multilingual_supplemented',(420,434))]:
            groups=[self.a.groups[gid] for gid in spec['game_groups']['G07-05'] if self.a.groups[gid]['population_id']==pop]
            self.assertEqual((sum(g['counts']['complete'] for g in groups),sum(g['counts']['attempted'] for g in groups)),expected)
        common=next(r for r in self.a.tables['all3-score-patterns'] if r['unique_administration_count']==395)
        self.assertEqual(common['outcomes']['coalicion-canaria'],62.1)
        a=selected('G07-07','e01_original');c=selected('G07-07','e01_retrospective')
        self.assertEqual((self.a.mixtures[a,'economic']['n'],self.a.mixtures[c,'economic']['n']),(6,11))
        for slot,expected in [('gpt6_sol',17.5),('gpt56_sol',23.375)]:
            a=selected('G07-08','e01_original',slot);c=selected('G07-08','e03_spanish',slot)
            self.assertEqual(abs(self.a.mixtures[c,'economic']['mean']-self.a.mixtures[a,'economic']['mean']),expected)

    def test_original_ids_and_views_retained(self):
        records=self.a.group_records
        for g in records.values():
            combined=[i for s in b.STRATA for i in g['all3_members'][s]]+g['incomplete_ids']
            self.assertEqual(sorted(combined),g['administration_ids'])
            self.assertEqual(len(combined),len(set(combined)))


class Guards(unittest.TestCase):
    def test_immutable_hashes(self):
        self.assertEqual(len(b.verify_inputs()),2)
        for path in [b.OLD,b.CANDIDATE,b.OLD/'new']:
            with self.assertRaises(ValueError):b.build(path)

    def test_fresh_process_network_and_writes_denied(self):
        code="""import build as b,socket
b.protect_inputs()
for action in [lambda:socket.socket(),lambda:open(b.OLD/'forbidden','w'),lambda:open(b.CANDIDATE/'forbidden','w')]:
 try:action()
 except PermissionError:pass
 else:raise AssertionError('guard failed')
"""
        r=subprocess.run([sys.executable,'-c',code],cwd=b.HERE,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)


if __name__=='__main__':
    unittest.main()
