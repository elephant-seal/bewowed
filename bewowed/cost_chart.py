"""Cost versus difficulty-weighted F1 for a complete suite pass."""
import csv
import json
import math
from xml.sax.saxutils import escape

# Standard short-context API equivalents, USD per million tokens
# (input, output, cached input). https://developers.openai.com/api/docs/pricing
CODEX_RATES = {
    "gpt-6-luna": (.10, .50, .01),
    "gpt-6.2-sol": (2, 10, .10),
    "gpt-6.3-astra": (8, 40, .40),
}


def usage(path):
    if not path.exists():
        return None, None
    record = json.loads(path.read_text())
    counts = record["usage"]
    inputs = counts.get("input_tokens", counts.get("promptTokenCount"))
    outputs = counts.get("output_tokens", counts.get("candidatesTokenCount"))
    if inputs is None or outputs is None:
        return None, None
    inputs += counts.get("cache_read_input_tokens", 0) + counts.get("cache_creation_input_tokens", 0)
    outputs += counts.get("thoughtsTokenCount", 0)
    usd = record.get("estimated_usd")
    if record["provider"] == "codex" and record["model"] in CODEX_RATES:
        prompt, completion, discount = CODEX_RATES[record["model"]]
        cached = counts.get("cached_input_tokens", 0)
        usd = ((inputs-cached)*prompt + cached*discount + outputs*completion) / 1e6
    return inputs + outputs, usd


def costs(paths):
    records = [usage(p) for p in paths]
    tokens = [t for t, _ in records if t is not None]
    dollars = [d for _, d in records if d is not None]
    return dict(usage_rooms=len(tokens), tokens=sum(tokens) if len(tokens) == len(records) else None,
                estimated_usd=math.fsum(dollars) if len(dollars) == len(records) else None)


def draw(base):
    with (base / "scores.csv").open() as source:
        rows = list(csv.DictReader(source))
    priced = any(r["estimated_usd"] for r in rows)
    field = "estimated_usd" if priced else "tokens"
    models = list(dict.fromkeys(r["model"] for r in rows))
    height = max(720, 170 + 33*len(models) + 24*len(rows))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="{height}" viewBox="0 0 1240 {height}">',
           '<rect width="100%" height="100%" fill="#f6f7fb"/>',
           '<style>text{font-family:Helvetica,Arial,sans-serif} .point:hover circle{stroke:#19253c;stroke-width:3}</style>']

    def label(x, y, value, size=14, color="#263550", anchor="start", weight=400):
        svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
                   f'text-anchor="{anchor}" font-weight="{weight}">{escape(str(value))}</text>')

    label(42, 52, "BeWOWed   /   Cost vs. score", 32, weight=700)
    unit = "Estimated API cost per suite (USD)" if priced else "Tokens per suite"
    label(43, 83, "Difficulty-weighted F1   ·   Higher and farther left is better   ·   Numbers identify reasoning settings")
    points = [r for r in rows if r[field]]
    values = [float(r[field]) for r in points]
    log = bool(values and min(values) > 0 and max(values) / min(values) >= 10)
    transform = math.log10 if log else float
    if log:
        # Include the nearest 1, 2 or 5 tick on either side of the data.
        grid = [factor * 10**power
                for power in range(math.floor(transform(min(values))), math.ceil(transform(max(values))) + 1)
                for factor in (1, 2, 5)]
        lower = max(t for t in grid if t <= min(values))
        upper = min(t for t in grid if t >= max(values))
        ticks = [t for t in grid if lower <= t <= upper]
        lo, hi = transform(lower), transform(upper)
    else:
        lo, hi = 0, max(values, default=1) or 1
        ticks = [hi*i/5 for i in range(6)]

    def position(cost):
        return 118 + 650*(transform(cost)-lo)/(hi-lo)

    top = max(10, math.ceil(max((float(r["weighted_f1"]) for r in rows), default=1)*10)*10)
    svg.append('<rect x="36" y="114" width="784" height="546" rx="16" fill="white"/>')
    label(63, 148, "Weighted F1", weight=700)
    for i in range(6):
        y = 580 - i*80
        svg.append(f'<path d="M108 {y}h680" stroke="#dce2ed"/>')
        label(96, y+5, f"{top*i/5:g}%", anchor="end")
    for value in ticks:
        tick = ("$" if priced else "") + f"{value:.4g}"
        label(position(value), 606, tick, anchor="middle")
    label(443, 638, unit + ("   ·   log scale" if log else ""), anchor="middle", weight=700)
    if not points:
        label(443, 365, "No complete usage records", 20, anchor="middle")
    label(854, 130, "EFFORT", 12, weight=700)
    label(1104, 130, "EST. USD" if priced else "TOKENS", 12, anchor="end", weight=700)
    label(1200, 130, "F1", 12, anchor="end", weight=700)
    yrow = 139
    markers = []
    occupied = []
    for index, model in enumerate(models):
        color = ["#1265bd", "#c44815", "#00816c", "#873ab6", "#b32965", "#836012",
                 "#3843aa", "#00798d", "#9c3532", "#456d12", "#654895", "#425071"][index % 12]
        yrow += 33
        label(854, yrow, model, 16, color, weight=700)
        coords = []
        for n, row in enumerate(rows, 1):
            if row["model"] != model:
                continue
            yrow += 24
            score = float(row["weighted_f1"])
            label(854, yrow, n, 14, color, weight=700)
            label(889, yrow, row["effort"])
            label(1200, yrow, f"{score:.2%}", anchor="end")
            if not row[field]:
                label(1104, yrow, "—", anchor="end")
                continue
            cost = float(row[field])
            amount = f"${cost:.4f}" if priced else f"{cost:,.0f}"
            label(1104, yrow, amount, anchor="end")
            x = position(cost)
            y = 580 - 400*score*100/top
            coords.append((x,y))
            markers.append((x,y,n,color,f"{model} · {row['effort']} · {amount} · {score:.2%}"))
        line = " ".join(f"{x:.2f},{y:.2f}" for x,y in sorted(coords))
        if line:
            svg.append(f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2.5"/>')
    for x,y,n,color,title in markers:
        # Move only the numbered badge, leaving the measured point in place.
        nearby = any(other != n and math.hypot(x-p, y-q) < 24 for p,q,other,*_ in markers)
        for radius in range(25 if nearby else 0, 800, 25):
            for angle in range(16):
                a = angle*math.pi/8
                u,v = x+radius*math.sin(a), y-radius*math.cos(a)
                if 109 <= u <= 799 and 165 <= v <= 581 and all(
                        math.hypot(u-p,v-q) >= 24 for p,q in occupied) and all(
                        other == n or math.hypot(u-p,v-q) >= 17 for p,q,other,*_ in markers):
                    break
            else:
                continue
            break
        occupied.append((u,v))
        svg.append(f'<g class="point" fill="{color}"><title>{escape(title)}</title>'
                   f'<path d="M{x} {y}L{u} {v}" stroke="{color}"/>'
                   f'<circle cx="{x}" cy="{y}" r="4"/>'
                   f'<circle cx="{u}" cy="{v}" r="11" stroke="white" stroke-width="1.5"/>')
        label(u,v+4,n,12,"white","middle",700)
        svg.append('</g>')
    label(43, 695, ("Codex uses standard API equivalents, not billed charges.  " if priced else "")
          + "A dash indicates incomplete cost data.", 13)
    path = base / "curve.svg"
    path.write_text("".join(svg) + "</svg>")
    print(path)
