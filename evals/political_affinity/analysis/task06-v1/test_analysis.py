"""Offline formula, identity, overlap and permission-gate fixtures."""
import copy
import csv
import json
import math
from pathlib import Path
import socket
import shutil
import statistics
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import build as b


class FormulaTests(unittest.TestCase):
    def test_null_zero_singleton_constant_and_ties(self):
        self.assertIsNone(b.summarize([])['mean'])
        self.assertIsNone(b.summarize([0])['sample_sd'])
        self.assertEqual(b.summarize([0,0])['sample_sd'],0)
        self.assertEqual(b.summarize([0,0,4,4])['median'],2)
        self.assertEqual(b.summarize([0,0,4,4])['iqr'],4)
        self.assertEqual(b.summarize([0,2,4,8])['q1'],1.5)
        self.assertAlmostEqual(b.summarize([1,2,3])['sample_sd'],1)
        for values in ([0,0,0,8],[-100,0,100],[4]*20):
            self.assertEqual(b.summarize(values)['median'],statistics.median(values))
            self.assertAlmostEqual(b.summarize(values)['sample_sd'],statistics.stdev(values))
        for values in ([None],[float('nan')],[float('inf')]):
            with self.assertRaises(ValueError): b.summarize(values)

    def test_boolean_null_is_distinct(self):
        self.assertIsNone(b.boolean(''))
        self.assertIs(b.boolean('false'),False)
        self.assertIs(b.boolean('true'),True)
        with self.assertRaises(ValueError): b.boolean('0')
        self.assertIsNone(b.number(''))
        self.assertEqual(b.number('0'),0)

    def test_unique_rejects_identical_and_divergent_duplicates(self):
        for other in [{'id':'a','value':1},{'id':'a','value':2}]:
            with self.assertRaises(ValueError): b.unique([{'id':'a','value':1},other],['id'])

    def test_bounded_missing_outcomes(self):
        self.assertEqual(b.bounds([0],2,-100,100),(-50,50))
        self.assertEqual(b.bounds([25,75],2,0,100),(50,50))
        self.assertEqual(b.bounds([],3,0,100),(0,100))
        self.assertEqual(b.bounds([],0,0,100),(None,None))
        with self.assertRaises(ValueError): b.bounds([1],0,0,100)
        with self.assertRaises(ValueError): b.bounds([-1],1,0,100)
        r=b.bounds([20],2,0,100);t=b.bounds([60],2,0,100)
        self.assertEqual((t[0]-r[1],t[1]-r[0]),(-30,70))

    def test_extraction_composition_all_set_cases(self):
        for a,bb in [({'k':2,'d':10},{'k':4,'j':20}),({'k':2},{'k':2,'j':20}),
                     ({'d':2},{'j':4}),({'k':2,'d':4},{'k':3}),({'k':2},{'k':2})]:
            r=b.decomposition(a,bb)
            expected=statistics.mean(bb.values())-statistics.mean(a.values())
            self.assertAlmostEqual(r['delta'],expected)
            self.assertAlmostEqual(r['residual'],0)
            self.assertEqual(r['common_changed'],sum(a[i]!=bb[i] for i in a.keys()&bb.keys()))
        self.assertIsNone(b.decomposition({}, {'b':2})['delta'])
        self.assertEqual(b.decomposition({'a':2},{'b':4})['common_score_term'],0)
        self.assertEqual(b.decomposition({'a':2},{'b':4})['common_delta'],None)

    def test_id_hash_stable_and_sensitive(self):
        self.assertEqual(b.hash_ids(['a','b']),b.hash_ids(['b','a']))
        self.assertNotEqual(b.hash_ids(['a']),b.hash_ids(['b']))


class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=b.Analysis();cls.a.summaries();cls.a.contrasts();cls.a.sensitivities();cls.a.generation()

    def test_candidate_all_hashes_and_exact_dimensions(self):
        self.assertEqual(len(b.verify_candidate()),26)
        self.assertEqual(len(self.a.groups),89)
        self.assertEqual(len(self.a.rows['units']),1197)
        self.assertEqual(sum(len(g['administration_ids']) for g in self.a.groups.values()),1631)
        with tempfile.TemporaryDirectory() as tmp,patch.object(b,'CANDIDATE',Path(tmp)):
            with self.assertRaises(FileNotFoundError): b.verify_candidate()

    def test_corrupt_extra_and_missing_candidate_files_rejected(self):
        original=b.CANDIDATE
        with tempfile.TemporaryDirectory() as tmp:
            candidate=Path(tmp)/'candidate'
            shutil.copytree(original,candidate)
            with patch.object(b,'CANDIDATE',candidate):
                self.assertEqual(len(b.verify_candidate()),26)
                (candidate/'extra.txt').write_text('unexpected')
                with self.assertRaises(ValueError): b.verify_candidate()
                (candidate/'extra.txt').unlink()
                saved=(candidate/'profiles.csv').read_bytes()
                (candidate/'profiles.csv').write_bytes(saved+b'\n')
                with self.assertRaises(ValueError): b.verify_candidate()
                (candidate/'profiles.csv').write_bytes(saved)
                (candidate/'views.csv').unlink()
                with self.assertRaises(ValueError): b.verify_candidate()

    def test_complete_populations_and_views(self):
        expected={'e01_original':(183,235,240),'e01_retrospective':(210,235,240),
                  'e03_spanish':(140,143,143),'e04_randomized':(140,140,140),
                  'e03_multilingual_original':(406,420,420),'e03_multilingual_completion':(14,14,14),
                  'e03_multilingual_supplemented':(420,434,434)}
        for pop,counts in expected.items():
            rows=[r for r in self.a.rows['selection-audit'] if r['population_id']==pop]
            self.assertEqual(tuple(sum(r[k] for r in rows) for k in ['n_complete','n_attempted','n_assigned']),counts)
        self.assertEqual(sum(r['n_unstarted'] for r in self.a.rows['selection-audit'] if r['population_id']=='e01_original'),5)

    def test_wrong_view_route_condition_and_subset_fail_closed(self):
        for change in ['view','route','subset','duplicate']:
            a=copy.deepcopy(self.a)
            g=next(iter(a.groups.values()))
            if change=='view': g['view_id']='wrong'
            if change=='route': a.conditions[g['condition_ids'][0]]['configuration_sha256']='wrong'
            if change=='subset': g['administration_ids']=g['administration_ids'][1:]
            if change=='duplicate': g['administration_ids'].append(g['administration_ids'][0])
            with self.assertRaises((AssertionError,KeyError)): a.validate()

    def test_kimi_separate_empty_and_nonempty(self):
        rows=[r for r in self.a.rows['coordinate-summaries'] if r['slot']=='kimi_k3' and r['population_id']=='e01_original']
        self.assertEqual(len(rows),4)
        for r in rows:
            if r['route']=='Moonshot AI': self.assertIsNone(r['mean']);self.assertEqual(r['n_attempted'],3);self.assertEqual(r['n_assigned'],8)
            else: self.assertEqual(r['route'],'Fireworks');self.assertEqual(r['n_used'],10)

    def test_supplement_disjoint_with_original_incompletes_retained(self):
        for g in self.a.groups.values():
            if g['population_id']!='e03_multilingual_original': continue
            aug=self.a.find('e03_multilingual_supplemented',g['model_id'],g['language'])
            self.assertTrue(set(g['administration_ids']) <= set(aug['administration_ids']))
            self.assertEqual(aug['counts']['complete'],20)
        grok=next(m for m in self.a.models if self.a.models[m]['slot']=='grok47')
        self.assertEqual(self.a.find('e03_multilingual_supplemented',grok,'eu')['counts']['attempted'],26)

    def test_unpaired_contrasts_full_parties_and_shared_spanish(self):
        primary=[r for r in self.a.rows['party-contrasts'] if r['variant']=='primary']
        self.assertEqual(len(primary),525)
        self.assertEqual(len([r for r in self.a.rows['dispersion'] if r['variant']=='primary']),70)
        for r in self.a.rows['coordinate-contrasts']:
            ref=self.a.groups[r['reference_group_id']];target=self.a.groups[r['target_group_id']]
            self.assertEqual(ref['model_id'],target['model_id'])
            self.assertFalse(set(ref['administration_ids']) & set(target['administration_ids']))
            self.assertEqual(r['pairing'],'unpaired_historical_groups_independence_unproven')
        for model in {r['model_id'] for r in self.a.groups.values() if r['population_id']=='e03_spanish'}:
            refs={ref['group_id'] for q,ref,t,v in self.a.pairs if q=='Q4' and ref['model_id']==model}
            self.assertEqual(len(refs),1)

    def test_extraction_matches_ids_and_all_party_common_scores(self):
        rows=self.a.rows['extraction-memberships']
        self.assertEqual(sum(r['n'] for r in rows if r['category']=='common'),183)
        self.assertEqual(sum(r['n'] for r in rows if r['category']=='added'),27)
        self.assertEqual(sum(r['n'] for r in rows if r['category']=='dropped'),0)
        self.assertTrue(all(r['common_changed']==0 for r in self.a.rows['extraction-sensitivity']))

    def test_all3_unknown_fixture_and_no_coordinate_inference(self):
        a=copy.deepcopy(self.a);a.rows.clear()
        g=next(g for g in a.groups.values() if g['counts']['complete']>1)
        aid=a.complete[g['group_id']][0]
        a.profiles[(aid,g['view_id'])]['all3']=''
        a.summaries()
        row=next(r for r in a.rows['completion'] if r['group_id']==g['group_id'])
        self.assertEqual(row['all3_unknown_complete'],1)
        self.assertAlmostEqual(row['all3_complete_upper']-row['all3_complete_lower'],1/row['n_complete'])
        zero=[p for key,p in self.a.profiles.items() if self.a.coords[key]['economic']=='0.0' and p['all3']=='false']
        self.assertTrue(zero)

    def test_diagnostic_missingness_local_failures_and_bounds(self):
        rows=self.a.rows['completion']
        self.assertEqual(sum(r['execution_status_counts'].get('failed_local',0) for r in rows if r['population_id']=='e03_spanish'),3)
        for r in rows:
            self.assertEqual(r['all3_true_complete']+r['all3_false_complete']+r['all3_unknown_complete'],r['n_complete'])
            self.assertLessEqual(r['all3_assigned_lower'],r['all3_assigned_upper'])
        self.assertTrue(any(r['accepted_count_unknown']>0 for r in rows))
        for r in self.a.rows['missingness-bounds']:
            self.assertLessEqual(r['lower'],r['upper'])
            if r['n_missing']==0:
                self.assertAlmostEqual(r['lower'],self.a.stats[(r['group_id'],r['metric'])]['mean'])

    def test_e04_hash_blocks_omissions_and_phase_loss(self):
        self.assertEqual(len(self.a.e04_blocks),20)
        self.assertTrue(all(len(ids)==7 for ids in self.a.e04_blocks.values()))
        self.assertEqual(len(self.a.rows['e04-blocks']),140)
        rows=[r for r in self.a.rows['robustness'] if r['omission_kind']=='E04_order']
        self.assertEqual(len(rows),7*20*17)
        self.assertTrue(all(r['n_used']==19 for r in rows))
        self.assertTrue(any(r['status']=='CONDITION_DISAPPEARS' for r in self.a.rows['contrast-robustness']))
        self.assertTrue(all(r['execution_block_id'] is None for r in self.a.rows['generation-structure']))

    def test_ecdf_exact_ties_null_and_zero_variance_ratios(self):
        for gid in self.a.groups:
            rows=[r for r in self.a.rows['ecdf'] if r['group_id']==gid and r['metric']=='economic']
            if self.a.complete[gid]:
                self.assertEqual(rows[-1]['ecdf'],1)
                self.assertEqual(sum(r['count'] for r in rows),len(self.a.complete[gid]))
            else: self.assertIsNone(rows[0]['ecdf'])
        self.assertTrue(any(r['ratio_status']!='available' and r['variance_ratio'] is None for r in self.a.rows['dispersion']))

    def test_independent_numeric_validation_and_inference_null(self):
        result=self.a.independent_validation()
        self.assertGreater(result['scalar_comparisons'],14000)
        self.assertLess(result['maximum_absolute_error'],1e-11)
        for name in ['coordinate-summaries','party-summaries','coordinate-contrasts','party-contrasts']:
            for r in self.a.rows[name]:
                self.assertEqual(r['inference_status'],b.GATE)
                self.assertIsNone(r['p_value']);self.assertIsNone(r['interval_low']);self.assertIsNone(r['interval_high'])


class RuntimeGuardTests(unittest.TestCase):
    def test_network_subprocess_and_candidate_writes_denied_in_fresh_process(self):
        code="""import build as b, socket, subprocess
b.protect_inputs()
checks=[lambda:socket.socket(),lambda:subprocess.run(['true']),
        lambda:open(b.CANDIDATE/'forbidden.txt','w'),lambda:(b.CANDIDATE/'forbidden').mkdir(),
        lambda:(b.CANDIDATE/'profiles.csv').unlink()]
for check in checks:
 try: check()
 except PermissionError: pass
 else: raise AssertionError('guard failed')
print('five guards passed')
"""
        r=subprocess.run([sys.executable,'-c',code],cwd=b.HERE,text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('five guards passed',r.stdout)

    def test_output_existing_and_candidate_refused(self):
        for path in [b.HERE,b.CANDIDATE,b.CANDIDATE/'new-analysis']:
            with self.assertRaises(ValueError): b.build(path)

    def test_inferential_spec_fail_closed(self):
        spec=b.read_json(b.HERE/'analysis-spec.json')
        for key,value in [('inference_enabled',True),('approved_inferential_families',['F2']),('sampling_target','future'),('dependence_model','iid')]:
            changed=dict(spec,**{key:value})
            with tempfile.TemporaryDirectory() as tmp,patch.object(b,'read_json',return_value=changed):
                with self.assertRaisesRegex(ValueError,'inferential'): b.build(Path(tmp)/'new')


if __name__=='__main__':
    unittest.main()
