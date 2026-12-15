import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from bewowed import cost_chart


class CostTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_cached_and_reasoning_are_subsets(self):
        path = self.base / "0.usage.json"
        path.write_text(json.dumps(dict(provider="codex", model="gpt-6.2-sol",
            usage=dict(input_tokens=1000, cached_input_tokens=800,
                       output_tokens=200, reasoning_output_tokens=150))))
        result = cost_chart.costs([path, path])
        self.assertEqual(result["tokens"], 2400)
        self.assertAlmostEqual(result["estimated_usd"], .00496)
        partial = cost_chart.costs([path, self.base / "missing"])
        self.assertEqual(partial, dict(usage_rooms=1, tokens=None, estimated_usd=None))

    def test_api_usage(self):
        path = self.base / "0.usage.json"
        path.write_text(json.dumps(dict(provider="google", estimated_usd=.01,
            usage=dict(promptTokenCount=100, candidatesTokenCount=20, thoughtsTokenCount=10))))
        self.assertEqual(cost_chart.usage(path), (130, .01))

    def test_overlapping_points_and_missing_data(self):
        for price, unit in [("0.01", "USD"), ("", "Tokens")]:
            (self.base / "scores.csv").write_text(
                "model,effort,weighted_f1,tokens,estimated_usd\n"
                f"A&B,low,.5,123,{price}\nA&B,medium,.5,123,{price}\nB,high,.3,,\n")
            cost_chart.draw(self.base)
            root = ElementTree.parse(self.base / "curve.svg")
            titles = root.findall(".//{*}title")
            self.assertEqual(len(titles), 2)
            self.assertIn("A&B · medium", titles[1].text)
            self.assertIn(unit, "".join(root.getroot().itertext()))
