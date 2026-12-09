#!/usr/bin/env python3
"""Draw the two charts from results/runs.csv as static SVG. Standard library only.

    python3 analysis/summarize.py && python3 analysis/charts.py

Writes results/charts/run_times.svg and results/charts/run_costs.svg.
"""
import csv
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "charts"

# Two categorical colors, checked for color-vision-deficiency separation; identity is also carried by row labels.
COLOR = {"freehand": "#257de0", "claude": "#f47230"}
NAME = {"freehand": "Freehand", "claude": "Claude Code"}
INK, INK2, GRID, AXIS, PENALTY = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#5a5a5a"
FONT = 'font-family="ui-sans-serif,system-ui,sans-serif"'
W = 760


def rows():
    out = []
    for r in csv.DictReader(open(ROOT / "results" / "runs.csv")):
        r["wall_min"] = float(r["wall_min"])
        r["cost"] = float(r["cost_exact_usd"])
        r["miss"] = float(r["cache_miss_usd"])
        r["waits"] = int(r["waits_over_5min"])
        out.append(r)
    return out


def text(x, y, s, size=11, fill=INK2, anchor="start", weight=None):
    w = f' font-weight="{weight}"' if weight else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{w}>{s}</text>'


def legend(x, y, items):
    """items: (color, label, shape). Returns SVG for a one-row legend starting at x."""
    out = []
    for color, label, shape in items:
        if shape == "dot":
            out.append(f'<circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{color}"/>')
        else:
            out.append(f'<rect x="{x}" y="{y - 9}" width="10" height="10" rx="2" fill="{color}"/>')
        out.append(text(x + 16, y, label, 11, INK2))
        x += 16 + 6.2 * len(label) + 22
    return "".join(out)


def run_times(data):
    left, right, top, row_h = 150, 40, 64, 40
    groups = [(t, h) for t in ("Task 1", "Task 2") for h in ("freehand", "claude")]
    height = top + row_h * len(groups) + 20 + 44
    xmax = 55
    sx = lambda v: left + (W - left - right) * v / xmax
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" {FONT} role="img" '
         f'aria-label="Wall-clock time of each run, by task and harness">',
         f'<rect width="{W}" height="{height}" fill="white"/>',
         text(16, 22, "Wall-clock time of every run (minutes, lower is better)", 14, INK, weight=600)]
    s.append(legend(16, 44, [(COLOR["freehand"], "Freehand", "dot"), (COLOR["claude"], "Claude Code", "dot")]))
    mx = 16 + (16 + 6.2 * len("Freehand") + 22) + (16 + 6.2 * len("Claude Code") + 22)
    s.append(f'<line x1="{mx + 4}" y1="{44 - 10}" x2="{mx + 4}" y2="{44 + 2}" stroke="{INK}" stroke-width="2"/>')
    s.append(text(mx + 14, 44, "median of the three runs", 11, INK2))
    bottom = top + row_h * len(groups) + 10
    for tick in range(0, xmax + 1, 10):
        s.append(f'<line x1="{sx(tick):.1f}" y1="{top}" x2="{sx(tick):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        s.append(text(sx(tick), bottom + 16, str(tick), 10, INK2, "middle"))
    s.append(text(sx(xmax / 2), bottom + 34, "minutes from start to the harness exiting", 11, INK2, "middle"))
    for i, (task, h) in enumerate(groups):
        y = top + row_h * i + row_h / 2 + 4
        g = sorted(r["wall_min"] for r in data if r["task"] == task and r["harness"] == h)
        if h == "freehand":
            s.append(text(16, y - 2, task, 12, INK, weight=600))
        s.append(text(left - 12, y + 4, NAME[h], 11, INK2, "end"))
        s.append(f'<line x1="{sx(g[0]):.1f}" y1="{y}" x2="{sx(g[-1]):.1f}" y2="{y}" stroke="{COLOR[h]}" stroke-width="2" stroke-opacity="0.35"/>')
        m = statistics.median(g)
        s.append(f'<line x1="{sx(m):.1f}" y1="{y - 11}" x2="{sx(m):.1f}" y2="{y + 11}" stroke="{INK}" stroke-width="2"/>')
        for v in g:
            s.append(f'<circle cx="{sx(v):.1f}" cy="{y}" r="6" fill="{COLOR[h]}" stroke="white" stroke-width="2"/>')
        s.append(text(sx(g[-1]) + 12, y + 4, f"{g[0]:g} to {g[-1]:g}", 11, INK))
        if i == 1:
            s.append(f'<line x1="16" y1="{top + row_h * 2 + 4}" x2="{W - 16}" y2="{top + row_h * 2 + 4}" stroke="{AXIS}"/>')
    s.append("</svg>")
    return "\n".join(s)


def run_costs(data):
    left, right, top, row_h, bar_h = 190, 70, 70, 26, 14
    order = [(t, h, f"r{n}") for t in ("Task 1", "Task 2") for h in ("freehand", "claude") for n in (1, 2, 3)]
    gap_after = {2: 6, 5: 22, 8: 6}          # extra space after a harness block and between tasks
    height = top + row_h * len(order) + sum(gap_after.values()) + 56
    xmax = 7
    sx = lambda v: left + (W - left - right) * v / xmax
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" {FONT} role="img" '
         f'aria-label="Cost of each run, with the part spent rewriting the prompt cache after waits over five minutes">',
         f'<rect width="{W}" height="{height}" fill="white"/>',
         text(16, 22, "Cost of every run (USD, lower is better)", 14, INK, weight=600),
         legend(16, 46, [(COLOR["freehand"], "Freehand", "bar"), (COLOR["claude"], "Claude Code", "bar"),
                         (PENALTY, "of which: cache rewritten after a wait over 5 minutes", "bar")])]
    y = top
    positions = []
    for i, key in enumerate(order):
        positions.append(y)
        y += row_h + gap_after.get(i, 0)
    bottom = y + 2
    for tick in range(0, xmax + 1):
        s.append(f'<line x1="{sx(tick):.1f}" y1="{top - 6}" x2="{sx(tick):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        s.append(text(sx(tick), bottom + 16, f"${tick}", 10, INK2, "middle"))
    s.append(f'<line x1="{sx(0):.1f}" y1="{top - 6}" x2="{sx(0):.1f}" y2="{bottom}" stroke="{AXIS}"/>')
    s.append(text(sx(xmax / 2), bottom + 34, "cost by the harness's own meter, list prices", 11, INK2, "middle"))
    by = {(r["task"], r["harness"], r["run"]): r for r in data}
    for (task, h, run), y in zip(order, positions):
        r = by[(task, h, run)]
        yc = y + row_h / 2
        if h == "freehand" and run == "r1":
            s.append(text(16, yc + 4, task, 12, INK, weight=600))
        s.append(text(left - 12, yc + 4, f"{NAME[h]} {run} · {r['wall_min']:.1f} min", 11, INK2, "end"))
        base, miss = r["cost"] - r["miss"], r["miss"]
        x0, x1, x2 = sx(0), sx(base), sx(r["cost"])
        if miss > 0:
            s.append(f'<rect x="{x0:.1f}" y="{yc - bar_h / 2}" width="{x1 - x0 - 1:.1f}" height="{bar_h}" fill="{COLOR[h]}"/>')
            # 2px surface gap between the segments; rounded data-end on the outer segment only.
            s.append(f'<path d="M{x1 + 1:.1f} {yc - bar_h / 2} H{x2 - 4:.1f} a4 4 0 0 1 4 4 V{yc + bar_h / 2 - 4} a4 4 0 0 1 -4 4 H{x1 + 1:.1f} Z" fill="{PENALTY}"/>')
        else:
            s.append(f'<path d="M{x0:.1f} {yc - bar_h / 2} H{x2 - 4:.1f} a4 4 0 0 1 4 4 V{yc + bar_h / 2 - 4} a4 4 0 0 1 -4 4 H{x0:.1f} Z" fill="{COLOR[h]}"/>')
        if miss > 0:
            # The gray segment is wide enough in every run to carry its own amount.
            s.append(text((x1 + x2) / 2, yc + 4, f"${miss:.2f}", 10, "#ffffff", "middle"))
        s.append(text(x2 + 8, yc + 4, f"${r['cost']:.2f}", 11, INK))
    s.append("</svg>")
    return "\n".join(s)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = rows()
    (OUT / "run_times.svg").write_text(run_times(data) + "\n")
    (OUT / "run_costs.svg").write_text(run_costs(data) + "\n")
    print("wrote", OUT / "run_times.svg", "and", OUT / "run_costs.svg")


if __name__ == "__main__":
    main()
