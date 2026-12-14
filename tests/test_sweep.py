import unittest

from sweep import configs, schedule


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
        self.assertEqual(seen, configs[:8] + [configs[11]])

    def test_max_cap(self):
        seen = []
        schedule(lambda m, e: seen.append((m, e)))
        self.assertEqual(
            seen, [c for c in configs if c[1] not in ("ultra", "persistent")]
        )

    def test_full_sweep(self):
        seen = []
        schedule(lambda m, e: seen.append((m, e)) or 1, finish_fast=False)
        self.assertEqual(seen, configs)
