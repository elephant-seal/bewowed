import json
from pathlib import Path
import tempfile
import unittest

from bewowed.__main__ import prepare, run, evaluate, validate
from bewowed.mock import predict


class RunnerTests(unittest.TestCase):
    def test_demo(self):
        with tempfile.TemporaryDirectory() as root:
            cases = Path(root) / "cases"
            output = Path(root) / "predictions"
            prepare(cases)
            inputs = cases / "inputs.jsonl"
            gold = cases / "gold.jsonl"
            with inputs.open() as source:
                for line in source:
                    self.assertEqual(set(json.loads(line)), {"id", "v", "task", "units", "classes", "views"})
            run(inputs, output, "mock")
            report = evaluate(gold, output)
            self.assertEqual(report["valid"], 12)
            self.assertTrue(any(r["tp"] == 2 and r["fp"] == r["fn"] == 1
                                for r in report["rooms"]))
            self.assertEqual(report, evaluate(gold, output))
            with self.assertRaises(FileExistsError):
                run(inputs, output, "mock")

    def test_bad_adapter_is_missing(self):
        with tempfile.TemporaryDirectory() as root:
            inputs = Path(root) / "request"
            inputs.write_text('{"id":"x"}\n')
            output = Path(root) / "response"
            run(inputs, output, "/usr/bin/true")
            self.assertEqual(output.read_text(), "")

    def test_bad_records(self):
        for key, value in [("confidence", float("nan")), ("confidence", True),
                           ("size", [1, 0, 1]), ("label", "alien"), ("center", [1])]:
            record = predict({"id": "q"})
            record["objects"][0][key] = value
            with self.assertRaises(ValueError):
                validate(record, "q")
        with self.assertRaises(ValueError):
            validate(predict({"id": "q"}), "other")
