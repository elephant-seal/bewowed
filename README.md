# BeWOWed

**Bench for World and Object Work - Easy to Difficult**

How many distinct objects can a model recognize and locate in a room? BeWOWed
starts with a small synthetic inventory test. It runs locally on Python 3.15+
with the standard library. No account, model weights or GPU are required.

## Cost vs. score

[![Cost vs. weighted F1 for 18 Codex settings. Astra Max and Ultra tied at 59.96%, with Ultra costing less.](results/suite/e22aa2b2c4/curve.svg)](results/suite/e22aa2b2c4/curve.svg)

Each point covers the same 12 synthetic rooms and three ARKitScenes visits.
Higher scores are better. Costs are API-equivalent estimates based on Codex
token usage. This run included Max, Ultra and Persistent before the suite
was capped at xhigh.

[Scores and costs](results/suite/e22aa2b2c4/scores.csv) ·
[Tier breakdown](results/suite/e22aa2b2c4/tiers.svg) ·
[Per-room results](results/suite/e22aa2b2c4/cases.csv)

## Run from the checkout

CI and local version managers use Python 3.15 via `.python-version`.
If your system Python is older, run `uv venv` and `source .venv/bin/activate` first.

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

## Connect providers for a run

Run `python3 suite.py` in a terminal. If no selected provider has an
environment key, the suite prompts privately. Press Enter to skip a provider.
Entered keys last for this run only. The suite starts inference after the
prompts. Use `--plan` to preview without prompts or inference.

The suite automatically uses all selected providers with environment keys.
Use `--provider NAME` to restrict the run. For CI, set environment variables.

| Provider | Environment variable |
|---|---|
| openai | OPENAI_API_KEY |
| anthropic | ANTHROPIC_API_KEY |
| google | GEMINI_API_KEY (or GOOGLE_API_KEY) |

### Optional keychain

Both `suite.py` and `sweep.py` ignore saved keys unless you pass `--keychain`.
Environment variables take precedence for each provider. To save keys once
and reuse them across runs, install the optional keyring dependency.

```sh
uv pip install keyring
python3 suite.py --configure
python3 suite.py --keychain --plan
python3 suite.py --keychain
```

Configuration saves only keys entered at the hidden prompts, then exits
without running inference. Enter leaves a key unchanged. Saved keys persist
across sessions in macOS Keychain, Windows Credential Manager or Linux
Secret Service until removed. The OS may ask you to unlock the store.
The suite uses the native backend directly and never falls back to a file.

Use `python3 suite.py --configure --provider google` to update one provider.
Use `python3 suite.py --forget --provider google` to remove one saved key or
`python3 suite.py --forget` to remove all BeWOWed keys from the store.
This leaves shell variables and provider-side credentials unchanged.

### Preview usage

```sh
python3 suite.py --plan
python3 suite.py --provider google --effort low --plan
```

The suite uses a [fixed model list](bewowed/models.py) taken from the
[OpenAI](https://developers.openai.com/api/docs/models),
[Anthropic](https://platform.claude.com/docs/en/about-claude/models/overview)
and [Google](https://aistudio.google.com/docs/thinking) catalogs on 2026-12-14.
New releases only enter the suite when this list is updated.

`--plan` previews configured providers offline. Without keys it shows the full
selection. It does not verify account access. At three efforts and 15 rooms,
allow up to 45 requests per model or 540 for all 12 models. Use `--provider`
to restrict the suite or `--provider NAME --model ID` to run one model.
Retries use the saved model list and provider mapping. Reports need no keys.

For each room, all direct APIs receive a single user message containing
the same tier instructions, output format, room JSON and ordered PNGs.
No separate system message, prior chat or tools are supplied. Provider
defaults and image processing can differ. Anthropic has a 16,384-token
output limit in this runner. OpenAI and Google use their defaults.
Codex adds its own harness context. Efforts
default to low, medium and high. Equal labels may represent different compute.
Numbered .usage.json files record timing and token counts. For one explicit
model, `--rates INPUT OUTPUT` estimates USD costs at per-million-token prices
before discounts. The standalone `sweep.py` runs one model by default
(OpenAI unless selected) and writes fresh API runs under results/api.
Use `--provider codex` for the original signed-in CLI matrix.

## Run both benchmark tiers

Run `python3 suite.py` for a shared sample of three validation visits and the
12 synthetic rooms. This sends images to all configured providers and consumes usage. See the ARKitScenes section below for terms.
Use `--scenes N`, `--seed N` and `--no-finish-fast` to adjust the sweep.

Open the printed `curve.svg` for **cost vs. difficulty-weighted F1**. Each
numbered point is one model and reasoning level across both tiers. Lines
connect settings by increasing cost. Codex runs stop at xhigh, including retries. To run all four permitted levels, use

```sh
python3 suite.py --provider codex --no-finish-fast
```

Cost is for one pass through all rooms at that setting. Codex estimates use
[standard API prices](https://developers.openai.com/api/docs/pricing) as of
2026-12-14, including cached input. These comparisons include CLI context and
do not represent subscription charges. Prices per million tokens in USD are
frozen in [cost_chart.py](bewowed/cost_chart.py).

| Model | Input | Output | Cached input |
|---|---:|---:|---:|
| gpt-6-luna | 0.10 | 0.50 | 0.01 |
| gpt-6.2-sol | 2 | 10 | 0.10 |
| gpt-6.3-astra | 8 | 40 | 0.40 |

Direct APIs use the estimates from `--rates`. Without pricing, the x-axis
shows total tokens. A dash marks missing data. Incomplete totals stay off
the plot. Retries include original usage for reused predictions when
available. The `usage_rooms`, `tokens` and `estimated_usd` columns in
`scores.csv` expose coverage and totals.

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
stops at perfect scores on both tiers or its last scheduled effort. An entire
tier timing out stops that model even in exhaustive mode.

| Request deadline in seconds | Low | Medium | High | XHigh | Max | Ultra | Persistent |
|---|---:|---:|---:|---:|---:|---:|---:|
| Synthetic | 120 | 150 | 180 | 240 | 300 | 360 | 480 |
| ARKitScenes | 240 | 300 | 360 | 480 | 600 | 720 | 960 |

These per-room ceilings include model startup and network time. They apply to
both suite.py and sweep.py. The standalone offline adapter still uses 60 seconds.

Results go into a fresh results/suite directory per run. scores.csv and
tiers.svg compare the tiers and aggregate. cases.csv shows individual F1,
status, cache use and new call durations. Use `python3 suite.py --report RUN`
to rebuild summaries offline. Use `python3 suite.py --retry RUN` to fetch
the same frames and rerun only failed or missing cases. Suite retries check
the prompt and input hashes. Older ARKitScenes pilot runs have no hashes, so
these use manifest and gold comparisons and assume unchanged image bytes
and prompt. New suite runs use fresh predictions for both tiers. Cached cases have no new elapsed time. Retries
measure recovery after failures and are not independent fresh samples.

## Compare reasoning levels with Codex

The optional sweep uses the signed-in Codex CLI and consumes model usage.
For a fresh run, use a new results directory. Keep existing results together
with their cases, since the runner reuses numbered responses and failure markers.

```sh
mkdir results
python3 -m bewowed prepare results/cases
python3 sweep.py --provider codex
python3 curves.py
```

Finish fast is on by default. Each model starts at low and advances through
medium, high and xhigh. The runner finishes all rooms at one level before
starting the next. It stops that model at the first perfect mean F1 or after
xhigh. Missing answers score zero. Perfect F1 allows imperfect box overlap.

Use `python3 sweep.py --provider codex --no-finish-fast` to fill all four levels.
Max, ultra and persistent remain available only in historical reports. Run `python3 curves.py`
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
credentials for the selected provider. This sends the sampled RGB frames and calibration
to the models. Review [Apple's license](https://github.com/apple/ARKitScenes/blob/main/LICENSE)
before use. The synthetic workflow above stays offline for fixture generation.

By default the sampler draws three different visit IDs without replacement
from the upright, 3D-annotated validation captures in Apple's raw metadata.
It chooses one capture per visit, skipping captures with no supported objects.
Use `--scenes 1` through `--scenes 10` to change the sample size.
Use `--seed 240141536813641` to repeat the pilot selection against the same
upstream data. Each invocation creates a fresh results/arkit subdirectory.
Finish fast applies independently to each model. Three scenes cost at most
36 Codex calls, even with `--no-finish-fast`.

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
