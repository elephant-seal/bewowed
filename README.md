# BeWOWed

**Bench for World and Object Work - Easy to Difficult**

How many distinct objects can a model recognize and locate in a room? BeWOWed
starts with a small synthetic inventory test. It runs locally on Python 3.9+
with the standard library. No account, model weights or GPU are required.

## Run from the checkout

Use fresh output paths. The runner refuses to replace an existing run.

```sh
python3 -m bewowed prepare cases
python3 -m bewowed run cases/inputs.jsonl predictions.jsonl
python3 -m bewowed score cases/gold.jsonl predictions.jsonl > report.json
python3 -m unittest discover -v
```

The demo uses 12 original synthetic rooms and a deliberately bad constant
predictor. It always reports one table and the same chair twice. In the
two-chair test room the category counts are perfect, but one chair is missing
and one detection is extra. Look for two matches, one false positive, one
false negative and F1 of 2/3 in the per-room results.

## Try a model

Replace the mock with a trusted local executable implementing the
[adapter protocol](PROTOCOL.md). Each invocation receives one JSON request
on stdin and writes one response to stdout. See [mock.py](bewowed/mock.py)
for the smallest example. Use absolute paths for model resources.

```sh
python3 -m bewowed run cases/inputs.jsonl model.jsonl --adapter ./my-adapter
python3 -m bewowed score cases/gold.jsonl model.jsonl
```

The process gets a fresh working directory, PATH and temporary HOME. It has
60 seconds to return a response of at most 65,536 bytes. Invalid results are
omitted and counted as failures by the scorer. This is process separation
only. Adapters can access the host filesystem and network. Use trusted code
and public demo data only. Keep model context fresh between requests.

## Interpret the report

The primary score averages room F1 at 0.50 3D box IoU. Matching maximizes
same-class pair count first and total overlap second. A valid empty prediction
on an empty room scores one. Missing responses score zero. Inspect completion
and count errors alongside F1. Keep the generated gold file with each run
because case IDs are freshly randomized.

This demo tests the harness. It cannot establish real-world performance or
independent hidden-test results. Next steps include paired photo budgets,
spatial questions, sandboxed submissions and independently annotated scenes.
