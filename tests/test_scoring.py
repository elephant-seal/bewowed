import unittest

from bewowed.scoring import match, score


def box(x, label="chair"):
    return {"label": label, "center": [x, 0, 0], "size": [3, 1, 1]}


def case(objects, name="r"):
    return {"v": 1, "id": name, "objects": objects}


def evaluate(truth, predictions, ignored=()):
    gold = dict(case(truth), ignored=list(ignored))
    return score([gold], [case([dict(obj, confidence=1) for obj in predictions])])


class InventoryTests(unittest.TestCase):
    def test_duplicate_chair_hides_miss_from_counts(self):
        table = box(9, "table")
        report = evaluate([box(0), box(5), table], [box(0), box(0), table])
        self.assertEqual(report["mean_f1"], 2 / 3)
        self.assertEqual(report["counts"]["mae"], 0)
        self.assertEqual(report["per_class"]["chair"]["fp"], 1)
        self.assertEqual(report["per_class"]["chair"]["fn"], 1)
        self.assertEqual(report["pooled"]["tp"], 2)
        self.assertEqual(report["confidence"][-1]["bin_accuracy"], 2 / 3)

    def test_wrong_class_still_localized(self):
        report = evaluate([box(0)], [box(0, "table")])
        self.assertEqual(report["pooled"]["fp"], 1)
        self.assertEqual(report["pooled"]["fn"], 1)
        self.assertEqual(report["class_agnostic"]["mean_f1"], 1)
        self.assertEqual(report["absent_false_alarm_rate"], 1 / 4)

    def test_empty_cases_and_failure_denominators(self):
        gold = [case([]), case([], "missing"), case([box(0)], "miss")]
        report = score(gold, [case([], "miss"), case([])])
        self.assertEqual(report["mean_f1"], 1 / 3)
        self.assertEqual(report["completion_rate"], 2 / 3)
        self.assertEqual(report["counts"]["pairs"], 10)
        self.assertEqual(report["empty"]["mean_f1"], 1)
        self.assertEqual(report["pooled"]["recall"], 0)
        self.assertIsNone(score(gold, [])["pooled"])

    def test_matching_maximizes_cardinality_before_overlap(self):
        # First prediction is exact for target zero but is the only
        # eligible prediction for target one.
        report = evaluate([box(0), box(1)], [box(0), box(-1)])
        self.assertEqual(report["mean_f1"], 1)
        self.assertEqual(report["mean_center_error_m"], 1)
        self.assertEqual(report["mean_iou"], 0.5)

    def test_maximum_overlap_then_stable_ties(self):
        objects = [box(0), box(0.5)]
        self.assertEqual(evaluate(objects, objects[::-1])["mean_iou"], 1)
        self.assertEqual(match(objects, [box(0.5)]), [(1, 0, 1)])
        self.assertEqual(match([box(0)], [box(0), box(0)]), [(0, 0, 1)])

    def test_threshold_is_inclusive(self):
        report = evaluate([box(0)], [box(1.00001)])
        self.assertEqual(report["mean_f1"], 0)
        self.assertEqual(report["iou_25"]["mean_f1"], 1)
        self.assertEqual(evaluate([box(0)], [box(1)])["mean_f1"], 1)

    def test_ignored_instance_absorbs_at_most_one_after_targets(self):
        report = evaluate([box(0)], [box(1)], ignored=[box(1)])
        self.assertEqual(report["pooled"]["tp"], 1)
        report = evaluate([], [box(1), box(1)], ignored=[box(1)])
        self.assertEqual(report["pooled"]["fp"], 1)
        self.assertEqual(report["counts"]["mae"], 1 / 5)
        self.assertEqual(evaluate([], [box(1)], ignored=[box(1)])["mean_f1"], 1)

    def test_invalid_case_sets(self):
        room = case([])
        for gold, predictions in [
            ([], []), ([room, room], []), ([room], [room, room]),
            ([room], [case([], "unknown")]),
        ]:
            with self.assertRaises(ValueError):
                score(gold, predictions)
