# BeWOWed reasoning sweep

Each point represents one pass through the same 12 demo rooms. Scores in scores.csv are fractions. The chart shows percentages. Reasoning settings are ordered categories, with no assumption of equal compute between levels.

The driver sweep.py uses the signed-in Codex CLI, with one ephemeral read-only session per room in a fresh temporary directory. Each session receives three PNG attachments in view order, the remaining request metadata, and the same prompt including the demo camera instructions. The prompt requests no tools. Tool use is not independently audited. No gold data is supplied in the prompt. The driver uses eight concurrent workers, with rooms in the outer loop. CLI startup, network and generation share a 60-second deadline. Concurrency and service latency may affect completion.

The driver replaces the stock mock adapter and subprocess wrapper. It uses the repository validator and the 65,536-byte response limit. Each numbered file stores the response or a failure marker, indexed from zero. Only validated responses go into predictions.jsonl. The repository scorer computes report.json. Mean F1 uses same-label matching at 0.50 3D IoU. Missing answers score zero. Valid-only mean F1 excludes missing rooms and may favor settings that skip harder rooms.

Run python3 curves.py from the repository root to regenerate the summaries without model calls. For a new run, preserve this directory and use a fresh results directory with cases prepared by python3 -m bewowed prepare results/cases before running python3 sweep.py --no-finish-fast to reproduce the full schedule. The default stops each model at perfect F1 or max.

These public synthetic fixtures are a harness demonstration. A single pass cannot establish repeatability or real-world performance.
