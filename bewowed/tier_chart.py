"""Plot equal-weight scores and both component curves without dependencies."""
import csv
from xml.sax.saxutils import escape


def draw(base, models, levels, weighted=False):
    with (base / "scores.csv").open() as source:
        data = {(r["model"], r["effort"]): r for r in csv.DictReader(source)}
    if not data:
        return
    levels = [e for e in levels if any((m, e) in data for m in models)]
    rows = (len(models) + 2) // 3
    offset = (rows - 1) * 28
    extra = max(0, len(models) - 3) * 35
    height = 680 + offset + extra
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {height}" width="1200" height="{height}">',
           '<rect width="1200" height="100%" fill="#f7f8fa"/>',
           '<g font-family="Helvetica,Arial,sans-serif" fill="#15293f">']

    def text(x, y, value, size=15, anchor="start", weight=400, color="#15293f"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
                   f'font-weight="{weight}" fill="{color}">{escape(str(value))}</text>')

    text(38, 51, "BeWOWed   /   Reasoning effort by tier", 31, weight=700)
    subtitle = "Weighted F1 (%)   ·   Synthetic / ARKitScenes  1:2   ·   IoU 25/50/75  1:2:3   ·   Raw pass and fail use IoU 50" if weighted else "Mean room F1 (%) at 0.50 IoU   ·   Each tier contributes 50%   ·   Missing answers score zero"
    text(38, 83, subtitle, 17)
    colors = [f"hsl({i*137 % 360},75%,32%)" for i in range(len(models))]
    for i, model in enumerate(models):
        text(42 + 385*(i%3), 126 + 28*(i//3), f"{i+1}. {model}", 16, weight=700, color=colors[i])
    svg.append(f'<g transform="translate(0,{offset})">')
    counts = [len((base / tier / "cases/gold.jsonl").read_text().splitlines())
              for tier in ("synthetic", "arkit")]
    titles = ["Aggregate", f"Synthetic  ·  {counts[0]} rooms", f"ARKitScenes  ·  {counts[1]} visits"]
    fields = ["aggregate_f1", "synthetic_f1", "arkit_f1"]
    if weighted:
        titles = ["Weighted F1", "Rooms passed (%)", "Rooms failed (%)"]
        fields = ["weighted_f1", "all_pass_pct", "all_fail_pct"]
    for panel, field in enumerate(fields):
        left = 27 + panel*390
        svg.append(f'<rect x="{left}" y="152" width="370" height="{476+extra}" rx="14" fill="white"/>')
        text(left+20, 190, titles[panel], 21, weight=700)
        for j in range(5):
            y = 454 - j*56
            text(left+39, y+5, j*25, 13, "end")
            svg.append(f'<path d="M{left+50} {y}h294" stroke="#e0e6eb"/>')
        xs = [left+62+270*i/max(1,len(levels)-1) for i in range(len(levels))]
        for x,e in zip(xs,levels):
            text(x, 486, e if len(levels)<=5 else e[:4], 13, "middle")
        for k, (model,color) in enumerate(zip(models,colors)):
            points = []
            y = 528+k*35
            text(left+15,y,k+1,14,weight=700,color=color)
            for x,e in zip(xs,levels):
                row = data.get((model,e))
                if row is None:
                    text(x,y,"—",13,"middle")
                    continue
                score = float(row[field]) / (100 if field.endswith("_pct") else 1)
                points.append((x,454-224*score))
                text(x,y,f"{100*score:.1f}",14,"middle",700,color)
            if points:
                coords = " ".join(f"{x},{v}" for x,v in points)
                svg.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2"/>')
                for x,v in points:
                    svg.append(f'<circle cx="{x}" cy="{v}" r="4" fill="{color}" stroke="white"/>')
    text(38, 658+extra, "Effort increases left to right. Dashes indicate untested settings.", 15)
    (base / ("weighted.svg" if weighted else "tiers.svg")).write_text("".join(svg) + "</g></g></svg>")
