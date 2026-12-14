"""Offline inventory metrics for validated v1 records. Distances are in metres."""

from collections import Counter
from math import dist, frexp, inf, ldexp
from statistics import fmean

from . import CLASSES


def iou(a, b):
    """Intersection over union of world-axis boxes."""
    # Normalize each axis independently so tiny or enormous valid
    # predicted volumes cannot underflow or overflow the union.
    first = second = overlap = 1.0
    for x, y, w, h in zip(a["center"], b["center"], a["size"], b["size"]):
        scale = ldexp(1.0, frexp(max(w, h))[1] - 1)
        w, h = w / scale, h / scale
        first *= w
        second *= h
        overlap *= max(0, min(w, h, (w + h) / 2 - abs(x - y) / scale))
    return overlap / (first + second - overlap) if overlap else 0.0


def _assignment(costs):
    """Hungarian minimum-cost assignment, rows <= columns, stable input order."""
    n, m = len(costs), len(costs[0])
    u, v = [0] * (n + 1), [0] * (m + 1)
    # Column zero temporarily holds the row seeking a free column.
    owner = [0] * (m + 1)
    for row in range(1, n + 1):
        owner[0] = row
        j = 0
        visited = set()
        slack = [inf] * (m + 1)
        previous = [0] * (m + 1)
        while owner[j]:
            visited.add(j)
            i = owner[j]
            delta = inf
            for k in range(1, m + 1):
                if k in visited:
                    continue
                reduced = costs[i - 1][k - 1] - u[i] - v[k]
                if reduced < slack[k]:
                    slack[k], previous[k] = reduced, j
                if slack[k] < delta:
                    delta, next_col = slack[k], k
            for k in range(m + 1):
                if k in visited:
                    u[owner[k]] += delta
                    v[k] -= delta
                else:
                    slack[k] -= delta
            j = next_col
        while j:
            owner[j] = owner[previous[j]]
            j = previous[j]
    return [(i - 1, j - 1) for j, i in enumerate(owner) if j and i]


def match(targets, predictions, threshold=0.5, *, class_aware=True):
    """Return (target index, prediction index, IoU) triples for eligible pairs."""
    if not targets or not predictions:
        return []
    flipped = len(targets) > len(predictions)
    rows, cols = (predictions, targets) if flipped else (targets, predictions)
    overlaps = [
        [iou(a, b) if not class_aware or a["label"] == b["label"] else 0 for b in cols]
        for a in rows
    ]
    # One extra match outweighs every possible IoU gain. Zero-cost edges
    # complete the rectangular assignment and are discarded afterwards.
    bonus = len(rows) + 1
    costs = [[-bonus - x if x >= threshold else 0 for x in row] for row in overlaps]
    return [
        (j, i, overlaps[i][j]) if flipped else (i, j, overlaps[i][j])
        for i, j in _assignment(costs)
        if costs[i][j]
    ]


def _mean(values):
    return fmean(values) if values else None


def _metrics(tp, fp, fn):
    denominator = 2 * tp + fp + fn
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / denominator if denominator else 1.0,
    }


def _counts(errors):
    return {
        "pairs": len(errors),
        "mae": _mean([abs(x) for x in errors]),
        "bias": _mean(errors),
        "exact_rate": _mean([x == 0 for x in errors]),
    }


def _evaluate(gold, answers, threshold, class_aware=True):
    rooms, overlaps, distances, outcomes = [], [], [], []
    predicted, actual, hits = Counter(), Counter(), Counter()
    errors, absent, empty = [], [], []
    for case in gold:
        targets = case["objects"]
        room = {"id": case["id"]}
        rooms.append(room)
        if case["id"] not in answers:
            room.update(status="missing", f1=0.0)
            continue

        objects = answers[case["id"]]
        pairs = match(targets, objects, threshold, class_aware=class_aware)
        matched = {j for _, j, _ in pairs}
        remaining = [j for j in range(len(objects)) if j not in matched]
        suppressed = match(
            case.get("ignored", []), [objects[j] for j in remaining],
            threshold, class_aware=class_aware,
        )
        ignored = {remaining[j] for _, j, _ in suppressed}
        counts = Counter()
        for j, obj in enumerate(objects):
            if j not in ignored:
                counts[obj["label"]] += 1
                outcomes.append((obj["confidence"], j in matched))
        truth = Counter(obj["label"] for obj in targets)
        predicted.update(counts)
        actual.update(truth)
        for i, j, overlap in pairs:
            hits[targets[i]["label"]] += 1
            overlaps.append(overlap)
            distances.append(dist(targets[i]["center"], objects[j]["center"]))

        differences = [counts[c] - truth[c] for c in CLASSES]
        errors.extend(differences)
        absent.extend(counts[c] > 0 for c in CLASSES if not truth[c])
        room.update(
            _metrics(len(pairs), len(remaining) - len(ignored), len(targets) - len(pairs)),
            status="ok", ignored=len(ignored), counts=_counts(differences),
        )
        if not targets:
            empty.append(room["f1"])

    valid = len(rooms) - sum(r["status"] == "missing" for r in rooms)
    tp = sum(hits.values())
    fp = sum(predicted.values()) - tp
    report = {
        "mean_f1": fmean(r["f1"] for r in rooms),
        "pooled": _metrics(tp, fp, sum(actual.values()) - tp) if valid else None,
        "mean_iou": _mean(overlaps),
        "mean_center_error_m": _mean(distances),
    }
    if class_aware:
        report["rooms"] = rooms
    if not class_aware or threshold != 0.5:
        return report

    report.update(
        valid=valid, missing=len(rooms) - valid,
        completion_rate=valid / len(rooms),
        empty={"valid": len(empty), "mean_f1": _mean(empty)},
        counts=_counts(errors),
        false_alarms_per_room=fp / valid if valid else None,
        absent_pairs=len(absent), absent_false_alarm_rate=_mean(absent),
        per_class={
            c: _metrics(hits[c], predicted[c] - hits[c], actual[c] - hits[c])
            for c in sorted(set(CLASSES) | set(predicted))
        } if valid else {},
        confidence=[],
    )
    for i in range(10):
        selected = [ok for p, ok in outcomes if p >= i / 10]
        bucket = [(p, ok) for p, ok in outcomes if i / 10 <= p < (i + 1) / 10 or (i == 9 and p == 1)]
        report["confidence"].append({
            "threshold": i / 10,
            "coverage": len(selected) / len(outcomes) if outcomes else None,
            "precision": _mean(selected),
            "bin_size": len(bucket),
            "bin_confidence": _mean([p for p, _ in bucket]),
            "bin_accuracy": _mean([ok for _, ok in bucket]),
        })
    return report


def score(gold, predictions):
    """Score validated cases, treating an omitted response as a failure."""
    ids = {case["id"] for case in gold}
    answers = {case["id"]: case["objects"] for case in predictions}
    if not gold or len(ids) != len(gold):
        raise ValueError("expected nonempty gold with unique IDs")
    if len(answers) != len(predictions) or answers.keys() - ids:
        raise ValueError("duplicate or unknown prediction ID")
    report = _evaluate(gold, answers, 0.5)
    report["iou_25"] = _evaluate(gold, answers, 0.25)
    report["iou_75"] = _evaluate(gold, answers, 0.75)
    report["class_agnostic"] = _evaluate(gold, answers, 0.5, class_aware=False)
    return report
