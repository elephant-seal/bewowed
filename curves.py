import json
import csv
import json
from sweep import historical_configs as configs, inputs, levels, root, summarize
import sys
from pathlib import Path

provider = None
if len(sys.argv) > 1:
    root = Path(sys.argv[1])
    cases = (root / "cases/gold.jsonl").read_text().splitlines()
    source = "ARKitScenes"
    if (root / "run.json").exists():
        manifest = json.loads((root / "run.json").read_text())
        provider = manifest["provider"]
        configs = manifest["configs"]
        if manifest["tier"] == "synthetic":
            source = "synthetic rooms"
else:
    cases = inputs()
    source = "synthetic rooms"
rows = [row for m, e in configs if (row := summarize(m, e, len(cases), root))]
if not rows:
    raise SystemExit("No complete settings found.")
with (root / "scores.csv").open("w") as file:
    w = csv.writer(file)
    w.writerow(
        "model effort mean_f1 valid timeouts invalid valid_only_mean_f1 pooled_f1 mean_matched_iou mean_f1_iou25".split()
    )
    w.writerows(rows)
with (root / "scenes.csv").open("w", newline="") as file:
    w = csv.writer(file)
    w.writerow("model effort scene status f1 tp fp fn".split())
    for model, effort, *_ in rows:
        directory = root / f"{model}-{effort}"
        report = json.loads((directory / "report.json").read_text())
        for i, room in enumerate(report["rooms"]):
            status = room["status"]
            if status == "missing":
                status = (directory / str(i)).read_text().strip()
            w.writerow([model, effort, room["id"], status, room["f1"],
                        room.get("tp"), room.get("fp"), room.get("fn")])
svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" width="1020" height="720" viewBox="0 0 1020 720"><rect width="100%" height="100%" fill="#fafaf7"/><g font-family="Helvetica,Arial" fill="#18273d">'
]


def label(x, y, t, size=15, anchor="start", color="#18273d", bold=400):
    svg.append(
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" font-weight="{bold}" font-size="{size}">{t}</text>'
    )


label(40, 51, "BeWOWed   /   Inventory by reasoning effort", 30, bold=700)
label(
    40,
    85,
    f"Mean room F1 (%) at 0.50 3D IoU   ·   {len(cases)} {source}   ·   Tier and effort deadlines   ·   Missing responses score zero",
    16,
)
colors = ["#057869", "#b64814", "#5844b8"]
models = list(dict.fromkeys(m for m, e in configs))
X = lambda j: 220 + 118 * j
Y = lambda n: 445 - 320 * n
for j in range(6):
    y = Y(j / 5)
    svg.append(f'<path d="M100 {y}H964" stroke="#d6dbde"/>')
    label(82, y + 5, str(j * 20), 14, "end")
for j, e in enumerate(levels):
    label(X(j), 476, e, 16, "middle")
label(40, 520, "F1 (%)", 14, bold=700)
label(126, 520, "Valid", 14, "middle", bold=700)
for k, m in enumerate(models):
    c = colors[k]
    pts = []
    y = 546 + k * 49
    label(40, y, provider or ["Luna", "Sol", "Astra"][k], 17, color=c, bold=700)
    subset = [r for r in rows if r[0] == m]
    label(
        126,
        y,
        str(sum(r[3] for r in subset)) + "/" + str(len(subset) * len(cases)),
        15,
        "middle",
    )
    by_effort = {r[1]: r for r in subset}
    for j, e in enumerate(levels):
        x = X(j)
        if e not in by_effort:
            label(x, y, "—", 16, "middle")
            continue
        valid = by_effort[e][3]
        label(x, y + 16, f"{valid}/{len(cases)} valid", 12, "middle",
              "#64748b" if valid == len(cases) else "#9d341e")
        f = by_effort[e][2]
        pts.append(f"{x},{Y(f)}")
        label(x, y, f"{100 * f:.1f}", 18, "middle", c, 700)
    svg.append(
        f'<polyline points="{" ".join(pts)}" fill="none" stroke="{c}" stroke-width="{7 - 2 * k}"/>'
    )
    for pt in pts:
        x, b = pt.split(",")
        svg.append(
            f'<circle cx="{x}" cy="{b}" r="{8 - 2 * k}" fill="{c}" stroke="white"/>'
        )
label(
    40,
    695,
    models[0] if provider else "GPT-6 Luna   /   GPT-6.2 Sol   /   GPT-6.3 Astra                                      —  Skipped or unsupported",
    15,
)
(root / "curve.svg").write_text("".join(svg) + "</g></svg>")
