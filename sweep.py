import argparse
import os
import secrets
from bewowed import arkit, providers
import json, base64, tempfile, subprocess, sys, concurrent.futures
from pathlib import Path
from bewowed.__main__ import validate, evaluate

root = Path("results").resolve()


def inputs():
    return (root / "cases/inputs.jsonl").read_text().splitlines()


levels = "low medium high xhigh max ultra persistent".split()
RUN_LEVELS = ("low", "medium", "high", "xhigh")
# Keep prior settings available to offline reports.
historical_configs = [
    (m, e)
    for n, m in enumerate(["gpt-6-luna", "gpt-6.2-sol", "gpt-6.3-astra"], 5)
    for e in levels[:n]
]
configs = [(m, e) for m, e in historical_configs if e in RUN_LEVELS]
demo = (
    """Use only the attached images in views order. No tools or file access. Inventory distinct objects across views of one synthetic room. """
    + Path("PROTOCOL.md").read_text().split("## Demo cameras")[1].split("## ARKitScenes cameras")[0]
    + """
"""
)
response_format = """Return only compact JSON {"v":1,"id":"request id","objects":[{"label":"one of classes","center":[x,y,z],"size":[dx,dy,dz],"confidence":0.9}]} in world metres. Positive sizes, confidence 0 to 1, empty list if empty. Request with images attached separately:
"""
prompt = demo + response_format


def deadline(tier, effort):
    seconds = (120, 150, 180, 240, 300, 360, 480)[levels.index(effort)]
    return seconds * {"synthetic": 1, "arkit": 2}[tier]


def run(job, directory=None, instruction=None, tier=None, client=None):
    (m, e), i, line = job
    d = (directory or root) / (m + "-" + e)
    d.mkdir(exist_ok=True)
    out = d / str(i)
    if out.exists():
        return
    req = json.loads(line)
    timeout = deadline(tier or ("arkit" if prompt.startswith(arkit.PROMPT) else "synthetic"), e)
    try:
        if client:
            images = [v.pop("png") for v in req["views"]]
            raw = client.predict(m, e, (instruction or prompt) + json.dumps(req), images,
                                 timeout, out.with_suffix(".usage.json"))
        else:
            raw = codex_predict(m, e, req, instruction, timeout, out.with_suffix(".usage.json"))
    except (TimeoutError, subprocess.TimeoutExpired):
        out.write_text("timeout")
        print(m, e, i, "timeout", flush=True)
        return
    try:
        if len(raw) > 65536:
            raise ValueError()
        validate(json.loads(raw), req["id"])
    except (ValueError, TypeError, OverflowError, RecursionError):
        out.write_text("invalid")
        out.with_suffix(".raw").write_bytes(raw)
        print(m, e, i, "invalid", flush=True)
        return
    out.write_bytes(raw)
    print(m, e, i, "ok", flush=True)


def child_environment():
    private = {name for name, _ in providers.DEFAULTS.values()} | {"GOOGLE_API_KEY"}
    return {k: v for k, v in os.environ.items() if k not in private}


def codex_predict(m, e, req, instruction, timeout, metadata):
    if e not in RUN_LEVELS:
        raise ValueError(f"Codex benchmark effort disabled: {e}")
    with tempfile.TemporaryDirectory() as tmp:
        args = [
            "codex",
            "exec",
            "--ephemeral",
            "--json",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "-s",
            "read-only",
            "-m",
            m,
            "-c",
            'model_reasoning_effort="' + e + '"',
            "-o",
            "answer",
        ]
        for j, v in enumerate(req["views"]):
            p = Path(tmp) / f"{j}.png"
            p.write_bytes(base64.b64decode(v.pop("png")))
            args += ["-i", str(p)]
        r = subprocess.run(
            args + ["-"],
            input=((instruction or prompt) + json.dumps(req)).encode(),
            cwd=tmp,
            env=child_environment(),
            capture_output=True,
            timeout=timeout,
        )
        if r.returncode:
            raise RuntimeError(r.stderr.decode()[-600:])
        for line in r.stdout.splitlines():
            event = json.loads(line)
            if event.get("type") == "turn.completed" and event.get("usage"):
                metadata.write_text(json.dumps(dict(provider="codex", model=m,
                                                    effort=e, usage=event["usage"]), indent=2))
        return (Path(tmp) / "answer").read_bytes()


def summarize(m, e, count, directory=None):
    root_dir = directory or root
    d = root_dir / (m + "-" + e)
    files = [d / str(i) for i in range(count)]
    if not all(p.exists() for p in files):
        return None
    data = [p.read_text() for p in files]
    pred = d / "predictions.jsonl"
    valid = [json.loads(s) for s in data if s not in ("timeout", "invalid")]
    pred.write_text("".join(json.dumps(x) + "\n" for x in valid))
    report = evaluate(root_dir / "cases/gold.jsonl", pred)
    (d / "report.json").write_text(json.dumps(report, indent=2))
    f = report["mean_f1"]
    return [
        m,
        e,
        f,
        len(valid),
        data.count("timeout"),
        data.count("invalid"),
        f * len(data) / len(valid) if valid else None,
        (report["pooled"] or {}).get("f1"),
        report["mean_iou"],
        report["iou_25"]["mean_f1"],
    ]


def schedule(measure, finish_fast=True, settings=None):
    solved = set()
    for model, effort in settings or configs:
        if effort not in RUN_LEVELS or (finish_fast and model in solved):
            continue
        if measure(model, effort) == 1.0:
            solved.add(model)


def main():
    parser = argparse.ArgumentParser(
        description="Run BeWOWed in ascending effort order."
    )
    parser.add_argument(
        "--finish-fast",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Stop each model at perfect mean F1 or xhigh "
        "(default). Disable to run every level through xhigh.",
    )
    global root, prompt
    parser.add_argument(
        "--arkit",
        action="store_true",
        help="Sample Apple ARKitScenes validation visits",
    )
    parser.add_argument("--scenes", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--seed", type=int)
    providers.options(parser)
    args = parser.parse_args()
    settings, client = providers.select(args, configs)
    if client:
        root = root / "api" / client.provider / secrets.token_hex(5)
        root.mkdir(parents=True)
        print(root, flush=True)
        (root / "run.json").write_text(json.dumps(dict(provider=client.provider,
            configs=settings, tier="arkit" if args.arkit else "synthetic"), indent=2))
    if args.arkit:
        seed = args.seed if args.seed is not None else secrets.randbits(48)
        if not client:
            root = root / "arkit" / f"{seed}-{secrets.token_hex(3)}"
            root.mkdir(parents=True)
            print(root, flush=True)
        prompt = arkit.PROMPT + response_format
        try:
            cases = arkit.sample(root, seed, args.scenes)
        finally:
            if not any(root.iterdir()):
                root.rmdir()
    else:
        if client:
            from bewowed.__main__ import prepare
            prepare(root / "cases")
        cases = inputs()
    with concurrent.futures.ThreadPoolExecutor(8) as pool:

        def measure(model, effort):
            jobs = [((model, effort), i, line) for i, line in enumerate(cases)]
            list(pool.map(lambda job: run(job, client=client), jobs))
            row = summarize(model, effort, len(cases))
            if row[4] == len(cases):
                raise SystemExit("All cases timed out. Stopping to conserve usage.")
            print(model, effort, f"mean F1 {row[2]:.1%}", flush=True)
            return row[2]

        schedule(measure, args.finish_fast, settings)
    if args.arkit or client:
        subprocess.run([sys.executable, "curves.py", str(root)], check=True, env=child_environment())


if __name__ == "__main__":
    main()
