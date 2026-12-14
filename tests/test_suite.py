import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import suite
import sweep


class SuiteTests(unittest.TestCase):
    def test_deadlines(self):
        for effort in sweep.levels:
            self.assertGreater(sweep.deadline('arkit', effort), sweep.deadline('synthetic', effort))
        for tier in suite.TIERS:
            values = [sweep.deadline(tier, e) for e in sweep.levels]
            self.assertEqual(values, sorted(set(values)))
            self.assertGreater(min(values), 60)

    def test_equal_weight(self):
        self.assertEqual(suite.aggregate({'synthetic':[0,0,1,12], 'arkit':[0,0,0,3]}), .5)

    def test_stop_after_timeout(self):
        with TemporaryDirectory() as d, patch.object(suite,'reuse',return_value=False):
            base = Path(d)
            for model in suite.MODELS:
                (base/'synthetic'/f'{model}-low').mkdir(parents=True)
            with patch.object(sweep,'run') as run, patch.object(sweep,'summarize',return_value=['','',0,0,1]):
                suite.evaluate_suite(base, {'synthetic':['a'],'arkit':['b']}, None, True)
                self.assertEqual(run.call_count, 3)

    def test_reuse_valid_only(self):
        with TemporaryDirectory() as d:
            source = Path(d) / 'old'
            target = Path(d) / 'new'
            line = '{"id":"a"}'
            for status in ('timeout', 'invalid'):
                source.write_text(status)
                self.assertFalse(suite.reuse(source, target, line))
                self.assertFalse(target.exists())
            source.write_text('{"id":"a","v":1,"objects":[]}')
            with self.assertRaises(ValueError):
                suite.reuse(source, target, '{"id":"b"}')
            self.assertTrue(suite.reuse(source, target, line))
            self.assertEqual(target.read_bytes(), source.read_bytes())

    def test_refuse_prompt_drift(self):
        with TemporaryDirectory() as d:
            base = Path(d)
            (base / 'run.json').write_text('{"input_hashes":{}}')
            with self.assertRaisesRegex(ValueError, "Prompt or inputs changed"):
                suite.evaluate_suite(base, dict(synthetic=['a'], arkit=['b']), base, True)

    def test_finish_fast_requires_both_tiers(self):
        with TemporaryDirectory() as d, patch.object(suite, "reuse", return_value=False):
            base = Path(d)
            for tier in suite.TIERS:
                for effort in ['low', 'medium']:
                    (base / tier / f'model-{effort}').mkdir(parents=True)
            def result(m, e, count, directory):
                f1 = float(e != 'low' or directory.name == 'synthetic')
                return [m, e, f1, count, 0]
            with patch.object(suite, 'MODELS', ['model']), \
                    patch.object(sweep, 'configs', [('model',e) for e in sweep.levels]), \
                    patch.object(sweep, 'run') as run, \
                    patch.object(sweep, 'summarize', result):
                suite.evaluate_suite(base, dict(synthetic=['a'], arkit=['b']), None, True)
                self.assertEqual(run.call_count, 4)

    def test_difficulty_and_raw_rates(self):
        def tier(values):
            def rooms(scores):
                return {"rooms": [{"f1": x} for x in scores]}
            return dict(rooms(values), iou_25=rooms(values), iou_75=rooms([0]*len(values)))
        rows = suite.breakdown({"synthetic": tier([1, 1]), "arkit": tier([.5])})
        result = suite.summary(rows)
        self.assertAlmostEqual(sum(r["weight"] for r in rows), 1)
        self.assertAlmostEqual(result["weighted_f1"], (1 + 2*.5)/3 * (1+2)/6)
        self.assertEqual(result["arkit_failed"], 1)
        self.assertEqual(result["synthetic_pass_pct"], 100)
        self.assertAlmostEqual(result["all_pass_pct"], 200/3)
        self.assertAlmostEqual(result["all_fail_pct"], 100/3)

    def test_empty_room_and_missing_answer(self):
        from bewowed.scoring import score
        cases = [dict(id=i, objects=[]) for i in range(2)]
        report = score(cases, cases[:1])
        rows = suite.breakdown(dict.fromkeys(suite.TIERS, report))
        for row in rows:
            self.assertEqual(row["pass_pct"], 50)
            self.assertEqual(row["fail_pct"], 50)
