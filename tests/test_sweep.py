import unittest

from sweep import configs, historical_configs, schedule


class SweepTests(unittest.TestCase):
    def test_per_model_stop_and_cap(self):
        seen = []

        def measure(model, effort):
            seen.append((model, effort))
            return (
                1
                if model.endswith("astra")
                or (model.endswith("sol") and effort == "high")
                else 0.999999
            )

        schedule(measure)
        self.assertEqual(seen, configs[:7] + [configs[8]])

    def test_budget_cap_including_legacy_settings(self):
        expected = [(m, e) for m in ("gpt-6-luna", "gpt-6.2-sol", "gpt-6.3-astra")
                    for e in ("low", "medium", "high", "xhigh")]
        self.assertEqual(configs, expected)
        for fast in (True, False):
            seen = []
            schedule(lambda m, e: seen.append((m, e)), fast, historical_configs)
            self.assertEqual(seen, expected)

    def test_full_sweep(self):
        seen = []
        schedule(lambda m, e: seen.append((m, e)) or 1, finish_fast=False)
        self.assertEqual(seen, configs)
