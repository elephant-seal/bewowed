"""Prepare, run and score independent inventory cases."""
import argparse
import json
import math
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from . import CLASSES


def number(x):
    return type(x) in (float, int) and math.isfinite(x)


def validate(record, case_id):
    if (set(record) != {"v", "id", "objects"} or record["v"] != 1
            or isinstance(record["v"], bool) or record["id"] != case_id):
        raise ValueError("invalid response header")
    objects = record["objects"]
    if not isinstance(objects, list) or len(objects) > 100:
        raise ValueError("invalid object list")
    for obj in objects:
        if set(obj) != {"center", "size", "confidence", "label"} or obj["label"] not in CLASSES:
            raise ValueError("invalid object")
        for key in ("center", "size"):
            vector = obj[key]
            if not isinstance(vector, list) or len(vector) != 3 or not all(map(number, vector)):
                raise ValueError("invalid coordinates")
        if min(obj["size"]) <= 0 or not number(obj["confidence"]) or not 0 <= obj["confidence"] <= 1:
            raise ValueError("invalid extent or confidence")


def prepare(directory):
    from .fixtures import rooms
    directory.mkdir()
    with (directory / "inputs.jsonl").open("x") as inputs, (directory / "gold.jsonl").open("x") as gold:
        for views, objects in rooms():
            uid = secrets.token_hex(12)
            request = dict(v=1, id=uid, task="inventory", units="m", classes=CLASSES, views=views)
            print(json.dumps(request), file=inputs)
            print(json.dumps(dict(v=1, id=uid, objects=objects)), file=gold)


def invoke(command, line):
    with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryFile() as output:
        subprocess.run(command, input=line.encode(), stdout=output, cwd=cwd,
                       env={"PATH": os.environ["PATH"], "HOME": cwd},
                       timeout=60, check=True, stderr=subprocess.DEVNULL)
        output.seek(0)
        data = output.read(65537)
        if len(data) > 65536:
            raise ValueError("response too large")
        return json.loads(data)


def run(inputs, destination, adapter):
    command = ([sys.executable, str(Path(__file__).with_name("mock.py"))]
               if adapter == "mock" else [str(Path(adapter).resolve(strict=True))])
    with inputs.open() as source, destination.open("x") as output:
        for line in source:
            uid = json.loads(line)["id"]
            try:
                result = invoke(command, line)
                validate(result, uid)
            except (subprocess.SubprocessError, ValueError, TypeError, OverflowError, RecursionError) as error:
                print(uid, type(error).__name__, file=sys.stderr)
                continue
            print(json.dumps(result), file=output, flush=True)


def evaluate(gold_path, predictions_path):
    from .scoring import score
    with gold_path.open() as source:
        gold = [json.loads(line) for line in source]
    pending = {row["id"] for row in gold}
    predictions = []
    with predictions_path.open() as source:
        for line in source:
            row = json.loads(line)
            if row["id"] not in pending:
                raise ValueError("unknown or duplicate case")
            validate(row, row["id"])
            pending.remove(row["id"])
            predictions.append(row)
    return score(gold, predictions)


def main():
    parser = argparse.ArgumentParser(prog="bewowed")
    commands = parser.add_subparsers(dest="action", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("directory", type=Path)
    runner = commands.add_parser("run")
    runner.add_argument("inputs", type=Path)
    runner.add_argument("predictions", type=Path)
    runner.add_argument("--adapter", default="mock")
    scorer = commands.add_parser("score")
    scorer.add_argument("gold", type=Path)
    scorer.add_argument("predictions", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.directory)
    elif args.action == "run":
        run(args.inputs, args.predictions, args.adapter)
    else:
        print(json.dumps(evaluate(args.gold, args.predictions), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
