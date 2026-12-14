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

## Run both benchmark tiers

Run `python3 suite.py` for a shared sample of three validation visits and the
12 synthetic rooms. This uses the signed-in Codex CLI, sends images to the
models and consumes usage. See the ARKitScenes section below for terms.
Use `--scenes N`, `--seed N` and `--no-finish-fast` to adjust the sweep.

The suite reports three complementary measures for each model and effort.

- **Difficulty-weighted F1** gives synthetic rooms one third of the score and
  ARKitScenes two thirds. Within each tier, average room F1 separately at
  0.25, 0.50 and 0.75 IoU, then combine those means with weights 1, 2 and 3
  divided by 6. These starting weights reward harder localization and real
  scenes. With three real visits, each accounts for 22.2% of the score.
- **Raw pass and fail percentages** give each room one vote at 0.50 IoU.
  A pass requires F1 = 1 (all scored objects matched by class, no extra
  scored predictions). A valid empty answer passes an empty room. Missing,
  invalid and timed-out answers fail. The default pool has 12 synthetic
  rooms and three real visits, so synthetic rooms supply 80% of the votes.
- **Original aggregate F1** remains available for comparison.

`weighted.svg` plots weighted F1 and raw percentages.
`scores.csv` stores F1 as fractions and pass/fail percentages on a 0–100 scale.
`splits.csv` includes each tier and threshold with its normalized weight,
F1 and raw pass/fail counts and percentages. The pooled `all` rows have zero
weight to avoid double counting. All three thresholds reuse the same answers.

Each tier averages room F1 at 0.50 3D IoU. The aggregate averages the two
tier scores with equal weight at the same model and effort. One real visit
therefore contributes one sixth of the default aggregate. A timeout or
invalid response scores zero. An untested tier has no aggregate. Each model
stops at perfect scores on both tiers or after max by default. An entire
tier timing out stops that model even in exhaustive mode.

| Codex deadline in seconds | Low | Medium | High | XHigh | Max | Ultra | Persistent |
|---|---:|---:|---:|---:|---:|---:|---:|
| Synthetic | 120 | 150 | 180 | 240 | 300 | 360 | 480 |
| ARKitScenes | 240 | 300 | 360 | 480 | 600 | 720 | 960 |

These per-room ceilings include model startup and network time. They apply to
both suite.py and sweep.py. The standalone offline adapter still uses 60 seconds.

Results go into a fresh results/suite directory per run. scores.csv and
curve.svg compare the tiers and aggregate. cases.csv shows individual F1,
status, cache use and new call durations. Use `python3 suite.py --report RUN`
to rebuild summaries offline. Use `python3 suite.py --retry RUN` to fetch
the same frames and rerun only failed or missing cases. Suite retries check
the prompt and input hashes. Older ARKitScenes pilot runs have no hashes, so
these use manifest and gold comparisons and assume unchanged image bytes
and prompt. By default the fixed synthetic tier reuses valid numbered outputs
from results when present. Cached cases have no new elapsed time. Retries
measure recovery after failures and are not independent fresh samples.

## Compare reasoning levels with Codex

The optional sweep uses the signed-in Codex CLI and consumes model usage.
For a fresh run, use a new results directory. Keep existing results together
with their cases, since the runner reuses numbered responses and failure markers.

```sh
mkdir results
python3 -m bewowed prepare results/cases
python3 sweep.py
python3 curves.py
```

Finish fast is on by default. Each model starts at low and advances through
medium, high, xhigh and max. The runner finishes all rooms at one level before
starting the next. It stops that model at the first perfect mean F1 or after
max. Missing answers score zero. Perfect F1 allows imperfect box overlap.

Use `python3 sweep.py --no-finish-fast` to fill every supported level,
including ultra and persistent where available. Run `python3 curves.py`
to chart all completed settings in results, including earlier cached runs.
Skipped levels have no score.

## Reference scenes

The public demo uses 12 original layouts from `bewowed/fixtures.py`.
Each has front, back and overhead views of gray boxes on a one-metre grid.
The 30 instances comprise 15 chairs, 7 tables, 4 cabinets, 3 sofas and 1 bed.
Scenes include an empty control, touching chairs, a four-chair dining layout,
a bed with a cabinet, and several mixed furniture arrangements. No external
room scans, photographs or furniture meshes are used.

## Real scenes from Apple ARKitScenes

Run `python3 sweep.py --arkit` from the checkout with network access and
a signed-in Codex CLI. This sends the sampled RGB frames and calibration
to the models. Review [Apple's license](https://github.com/apple/ARKitScenes/blob/main/LICENSE)
before use. The synthetic workflow above stays offline for fixture generation.

By default the sampler draws three different visit IDs without replacement
from the upright, 3D-annotated validation captures in Apple's raw metadata.
It chooses one capture per visit, skipping captures with no supported objects.
Use `--scenes 1` through `--scenes 10` to change the sample size.
Use `--seed 240141536813641` to repeat the pilot selection against the same
upstream data. Each invocation creates a fresh results/arkit subdirectory.
Finish fast applies independently to each model. Three scenes cost at most
45 model calls by default, or 54 with `--no-finish-fast`.

Every model and effort sees the same three calibrated low-resolution RGB
frames per visit. They come from the middle of each third of the synchronized
frame sequence. The sample, seed, visit IDs, video IDs and timestamps are
recorded in manifest.json. No depth, mesh, object labels or boxes are provided
as scene evidence. The prompt lists the five allowed categories.

Scores cover all annotations in those categories for the selected capture,
including objects outside the sampled views. The scorer uses the world-aligned
envelope of each oriented box. This measures whole-scene estimation from
partial observations. A low score can reflect limited coverage and pose
estimation as well as recognition. Compare models within a run. The suite reports the tiers separately alongside a project-specific aggregate.
These numbers are not comparable with Apple's 3D detection scores.

The loader reads ZIP ranges into memory, rejects servers that ignore the
range, and never extracts archives to disk. Each model call uses its own
temporary directory, removed on success, error or timeout. Run folders keep
only the manifest, gold boxes, responses, reports, scores.csv and curve.svg.
Use `python3 curves.py results/arkit/RUN_DIRECTORY` to regenerate summaries
without network or model calls.

Dataset credit: Baruch et al., [ARKitScenes](https://github.com/apple/ARKitScenes),
NeurIPS Datasets and Benchmarks, 2021.
