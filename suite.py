"""Score the synthetic and real tiers at the same reasoning settings."""
import argparse
import csv
import hashlib
import json
import secrets
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import fmean

import sweep
from bewowed import arkit, cost_chart, tier_chart, providers
from bewowed.__main__ import prepare, validate

TIER_WEIGHTS = {"synthetic": 1, "arkit": 2}
IOU_WEIGHTS = {25: 1, 50: 2, 75: 3}
TIERS = tuple(TIER_WEIGHTS)


def breakdown(reports):
    """One row per tier and overlap threshold, plus unweighted room totals."""
    splits = []
    for cutoff, weight in IOU_WEIGHTS.items():
        combined = []
        for tier in (*TIERS, "all"):
            if tier == "all":
                rooms = combined
                share = 0
            else:
                report = reports[tier]
                rooms = (report if cutoff == 50 else report[f"iou_{cutoff}"])["rooms"]
                combined.extend(rooms)
                share = (TIER_WEIGHTS[tier] / sum(TIER_WEIGHTS.values())
                         * weight / sum(IOU_WEIGHTS.values()))
            passed = sum(r["f1"] == 1 for r in rooms)
            failed = len(rooms) - passed
            splits.append(dict(tier=tier, iou=cutoff/100, weight=share,
                               mean_f1=fmean(r["f1"] for r in rooms),
                               passed=passed, failed=failed,
                               pass_pct=100*passed/len(rooms), fail_pct=100*failed/len(rooms)))
    return splits


def summary(splits):
    standard = {r["tier"]: r for r in splits if r["iou"] == .5}
    return dict(weighted_f1=sum(r["weight"] * r["mean_f1"] for r in splits),
                **{f"{t}_{key}": r[key] for t, r in standard.items()
                   for key in ("passed", "failed", "pass_pct", "fail_pct")})
MODELS = list(dict.fromkeys(m for m, _ in sweep.configs))


def aggregate(rows):
    return fmean(rows[t][2] for t in TIERS)


def reuse(source, destination, line):
    if not source.is_file():
        return False
    raw = source.read_bytes()
    if raw in (b"timeout", b"invalid"):
        return False
    validate(json.loads(raw), json.loads(line)["id"])
    destination.parent.mkdir(exist_ok=True)
    destination.write_bytes(raw)
    usage = source.with_suffix(".usage.json")
    if usage.exists():
        shutil.copyfile(usage, destination.with_suffix(".usage.json"))
    return True


def sources(prior):
    if prior and (prior / "run.json").is_file():
        return {tier: prior / tier for tier in TIERS}
    return {"synthetic": sweep.root, "arkit": prior}


def setup(base, seed, count, prior):
    old = sources(prior)
    synthetic, real = [base / t for t in TIERS]
    synthetic.mkdir(parents=True)
    real.mkdir()
    if prior:
        manifest = json.loads((old["arkit"] / "manifest.json").read_text())
        seed, count = manifest["seed"], len(manifest["scenes"])
    if (old["synthetic"] / "cases/inputs.jsonl").exists():
        (synthetic / "cases").mkdir()
        for name in ("inputs.jsonl", "gold.jsonl"):
            shutil.copyfile(old["synthetic"] / "cases" / name, synthetic / "cases" / name)
    else:
        prepare(synthetic / "cases")
    cases = {"synthetic": (synthetic / "cases/inputs.jsonl").read_text().splitlines(),
             "arkit": arkit.sample(real, seed, count)}
    if prior:
        for path in ("manifest.json", "cases/gold.jsonl"):
            if (real / path).read_bytes() != (old["arkit"] / path).read_bytes():
                raise ValueError("Sample changed, refusing to reuse predictions")
    return cases


def evaluate_suite(base, cases, prior, fast, settings=None, clients=None):
    settings = settings or sweep.configs
    models = list(dict.fromkeys(m for m, _ in settings))
    prompts = {"synthetic": sweep.demo + sweep.response_format,
               "arkit": arkit.PROMPT + sweep.response_format}
    hashes = {t: hashlib.sha256((prompts[t] + "\n".join(cases[t])).encode()).hexdigest()
              for t in TIERS}
    previous = sources(prior)
    if prior and (prior / "run.json").is_file():
        if json.loads((prior / "run.json").read_text())["input_hashes"] != hashes:
            raise ValueError("Prompt or inputs changed, refusing to reuse predictions")
    owners = {m: clients[m].provider if clients else "codex" for m in models}
    unique = set(owners.values())
    (base / "run.json").write_text(json.dumps(dict(input_hashes=hashes,
        configs=settings, providers=owners,
        provider=next(iter(unique)) if len(unique) == 1 else "multiple",
        prior=str(prior) if prior else None, finish_fast=fast,
        deadlines={t: {e:sweep.deadline(t,e) for e in sweep.RUN_LEVELS} for t in TIERS}), indent=2))

    def model_run(model):
        client = clients[model] if clients else None
        for m, effort in settings:
            if m != model or effort not in sweep.RUN_LEVELS:
                continue
            key = f"{m}-{effort}"
            scores = {}
            for tier in TIERS:
                directory = base / tier
                old = previous[tier]

                def one(pair):
                    i, line = pair
                    path = Path(key) / str(i)
                    if old and prior and reuse(old / path, directory / path, line):
                        return "cached", 0
                    start = time.monotonic()
                    sweep.run(((m, effort), i, line), directory, prompts[tier], tier, client=client)
                    return "new", round(time.monotonic() - start, 2)

                timings = list(workers.map(one, enumerate(cases[tier])))
                (directory / key / "timings.json").write_text(json.dumps(timings))
                row = sweep.summarize(m, effort, len(cases[tier]), directory)
                scores[tier] = row
                print(key, tier, f"{row[2]:.1%}", row[3], "valid", flush=True)
                if row[4] == len(cases[tier]):
                    print("Stopping", m, "after a full tier timed out", flush=True)
                    return
            if fast and aggregate(scores) == 1:
                return

    with ThreadPoolExecutor(8) as workers, ThreadPoolExecutor(min(8, len(models))) as lanes:
        list(lanes.map(model_run, models))


def report(base):
    path = base / "run.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    settings = manifest.get("configs", sweep.historical_configs)
    models = list(dict.fromkeys(m for m, _ in settings))
    details = []
    with (base / "scores.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        columns = "model effort synthetic_f1 arkit_f1 aggregate_f1 synthetic_valid arkit_valid timeouts invalid cached new".split()
        header = False
        for m, effort in settings:
            scores = {}
            times = []
            usage_paths = []
            for t in TIERS:
                directory = base / t
                timings = directory / f"{m}-{effort}" / "timings.json"
                if timings.exists():
                    entries = json.loads(timings.read_text())
                    scores[t] = sweep.summarize(m, effort, len(entries), directory)
                    times.extend(entries)
                    usage_paths.extend(timings.parent / f"{i}.usage.json" for i in range(len(entries)))
            if len(scores) == len(TIERS):
                a, b = scores.values()
                cached = sum(kind == "cached" for kind, _ in times)
                splits = breakdown({t: json.loads((base/t/f"{m}-{effort}"/"report.json").read_text())
                                    for t in TIERS})
                details.extend(dict(model=m, effort=effort, **row) for row in splits)
                extra = summary(splits) | cost_chart.costs(usage_paths)
                if not header:
                    writer.writerow(columns + list(extra))
                    header = True
                writer.writerow([m, effort, a[2], b[2], aggregate(scores), a[3], b[3],
                                 a[4]+b[4], a[5]+b[5], cached, len(times)-cached, *extra.values()])
        if not header:
            writer.writerow(columns)

    with (base / "splits.csv").open("w", newline="") as file:
        if details:
            writer = csv.DictWriter(file, fieldnames=list(details[0]))
            writer.writeheader()
            writer.writerows(details)

    with (base / "cases.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow("model effort tier scene status f1 source elapsed_s deadline_s passed".split())
        for m, effort in settings:
            for t in TIERS:
                folder = base / t / f"{m}-{effort}"
                if not (folder/"timings.json").exists():
                    continue
                times = json.loads((folder/"timings.json").read_text())
                rooms = json.loads((folder/"report.json").read_text())["rooms"]
                for i, (room, (source, elapsed)) in enumerate(zip(rooms, times)):
                    status = room["status"]
                    if status == "missing":
                        status = (folder / str(i)).read_text().strip()
                    writer.writerow([m, effort, t, room["id"], status, room["f1"],
                                     source, elapsed if source == "new" else "",
                                     sweep.deadline(t, effort) if source == "new" else "", room["f1"] == 1])
    cost_chart.draw(base)
    tier_chart.draw(base, models, sweep.levels)
    tier_chart.draw(base, models, sweep.levels, weighted=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--report", type=Path, help="Regenerate outputs offline")
    parser.add_argument("--retry", type=Path, help="Previous suite or ARKitScenes pilot directory")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--scenes", type=int, default=3, choices=range(1,11))
    parser.add_argument("--finish-fast", action=argparse.BooleanOptionalAction, default=True)
    mode.add_argument("--configure", action="store_true", help="Save keys in the OS keychain and exit")
    mode.add_argument("--forget", action="store_true", help="Remove saved keys and exit")
    parser.add_argument("--plan", action="store_true", help="List models without running inference")
    providers.options(parser)
    args = parser.parse_args()
    if args.configure or args.forget:
        if args.plan or args.retry or args.model or args.effort or args.rates:
            parser.error("Use --configure or --forget alone or with --provider.")
        return providers.manage(args.provider, args.forget)
    if args.report:
        return report(args.report)
    settings, clients = providers.suite_plan(args, sweep.configs)
    active = [(m, e) for m, e in settings if e in sweep.RUN_LEVELS]
    for model in dict.fromkeys(m for m, _ in active):
        provider = clients[model].provider if clients else "codex"
        print(provider, model, ", ".join(e for m, e in active if m == model))
    visits = args.scenes
    if args.retry:
        visits = len(json.loads((sources(args.retry)["arkit"] / "manifest.json").read_text())["scenes"])
    fixture = sources(args.retry)["synthetic"] / "cases/inputs.jsonl"
    rooms = len(fixture.read_text().splitlines()) if fixture.exists() else 12
    print(f"Up to {len(active) * (rooms + visits)} inference requests", flush=True)
    if args.plan:
        return
    base = sweep.root / "suite" / secrets.token_hex(5)
    print(base, flush=True)
    cases = setup(base, args.seed if args.seed is not None else secrets.randbits(48),
                  args.scenes, args.retry)
    try:
        evaluate_suite(base, cases, args.retry, args.finish_fast, active, clients)
    finally:
        report(base)


if __name__ == "__main__":
    main()
