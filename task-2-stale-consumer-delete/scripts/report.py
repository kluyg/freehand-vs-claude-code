#!/usr/bin/env python3
"""Summarize the trial runs under runs/ as a table, and write runs/summary.md.

Costs are each harness's own estimate. For the real bill, give each harness its own API key
(ANTHROPIC_API_KEY_FREEHAND / ANTHROPIC_API_KEY_CLAUDE) and read the usage per key in the Console.
"""
import json
import statistics
import sys
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / "runs"


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def events(path):
    try:
        for line in path.read_text(errors="replace").splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    yield json.loads(line)
                except ValueError:
                    pass
    except OSError:
        return


def read_run(d):
    meta, grade = load(d / "meta.json"), load(d / "grade.json")
    harness = meta.get("harness") or d.name.split("-")[0]
    row = {
        "run": d.name, "harness": harness, "version": meta.get("harness_version", "?"),
        "resolved": grade.get("resolved"),
        "heldout": f"{grade.get('heldout_passed', '?')}/{grade.get('heldout_runs', '?')}",
        "subtests": f"{grade.get('heldout_subtests_ok', '?')}/{grade.get('heldout_subtests_total', '?')}",
        "regression": "ok" if grade.get("regression_ok") else ("FAIL" if grade else "?"),
        "status": grade.get("status", "not graded"),
        "wall_min": round(meta["wall_seconds"] / 60, 1) if "wall_seconds" in meta else None,
        "timed_out": meta.get("timed_out", False),
        "src_files": len(grade.get("source_files_changed", [])),
        "tests_added": len(grade.get("tests_added", [])),
        "lines": f"+{grade.get('lines_added', '?')}/-{grade.get('lines_removed', '?')}",
        "cost": None, "model_calls": None, "tool_calls": None, "in_tok": None, "out_tok": None,
        "ctx_edits": None, "end": "no result event",
    }
    evs = list(events(d / "events.jsonl"))
    result = next((e for e in reversed(evs) if e.get("type") == "result"), None)
    if result and harness == "freehand":
        u = result.get("usage") or {}
        row.update(cost=u.get("cost_usd"), model_calls=u.get("model_calls"), tool_calls=u.get("tool_calls"),
                   in_tok=u.get("input_tokens"), out_tok=u.get("output_tokens"),
                   ctx_edits=sum(1 for e in evs if e.get("type") == "context_edit"),
                   end=str(result.get("status")))
    elif result and harness == "claude":
        u = result.get("usage") or {}
        in_tok = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        msg_ids, tools = set(), 0
        for e in evs:
            if e.get("type") == "assistant":
                m = e.get("message") or {}
                msg_ids.add(m.get("id"))
                tools += sum(1 for c in (m.get("content") or []) if isinstance(c, dict) and c.get("type") == "tool_use")
        row.update(cost=result.get("total_cost_usd"), model_calls=len(msg_ids) or result.get("num_turns"),
                   tool_calls=tools, in_tok=in_tok or None, out_tok=u.get("output_tokens"),
                   end=str(result.get("subtype") or ("error" if result.get("is_error") else "ok")))
    try:
        row["denied"] = sum(1 for line in (d / "egress.log").read_text(errors="replace").splitlines() if "DENIED" in line)
    except OSError:
        row["denied"] = None
    return row


def fmt(v, spec=""):
    if v is None:
        return "?"
    return format(v, spec) if spec else str(v)


def median(rows, key):
    vals = [r[key] for r in rows if isinstance(r[key], (int, float))]
    return statistics.median(vals) if vals else None


def main():
    dirs = sorted(d for d in RUNS.glob("*") if d.is_dir() and d.name.split("-")[0] in ("freehand", "claude")
                  and not d.name.endswith("-smoke"))
    if not dirs:
        sys.exit(f"no runs found under {RUNS}")
    rows = [read_run(d) for d in dirs]
    out = ["| run | resolved | held-out | subtests | regression | wall min | cost $ | model calls | tool calls | in tok | out tok "
           "| ctx edits | patch | tests added | blocked net | end |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append("| {run} | {res} | {heldout} | {subtests} | {regression} | {wall} | {cost} | {mc} | {tc} | {it} | {ot} | {ce} "
                   "| {sf} src, {lines} | {ta} | {dn} | {end} |".format(
                       run=r["run"], res={True: "YES", False: "no", None: "?"}[r["resolved"]], heldout=r["heldout"], subtests=r["subtests"],
                       regression=r["regression"], wall=fmt(r["wall_min"]) + (" (cap)" if r["timed_out"] else ""),
                       cost=fmt(r["cost"], ".2f"), mc=fmt(r["model_calls"]), tc=fmt(r["tool_calls"]),
                       it=fmt(r["in_tok"], ","), ot=fmt(r["out_tok"], ","), ce=fmt(r["ctx_edits"]) if r["harness"] == "freehand" else "n/a",
                       sf=r["src_files"], lines=r["lines"], ta=r["tests_added"], dn=fmt(r["denied"]), end=r["end"]))
    out += ["", "| harness | version | runs | resolved | median wall min | median cost $ | median model calls |",
            "|---|---|---|---|---|---|---|"]
    for h in ("freehand", "claude"):
        hr = [r for r in rows if r["harness"] == h]
        if hr:
            out.append(f"| {h} | {hr[-1]['version']} | {len(hr)} | {sum(1 for r in hr if r['resolved'])}/{len(hr)} "
                       f"| {fmt(median(hr, 'wall_min'))} | {fmt(median(hr, 'cost'), '.2f')} | {fmt(median(hr, 'model_calls'))} |")
    out += ["", "Notes: cost is each harness's own estimate at list prices. Input tokens are counted differently by the "
            "two harnesses, so compare them with care. With a handful of runs per side, treat differences as leads, not results."]
    text = "\n".join(out)
    print(text)
    (RUNS / "summary.md").write_text(text + "\n")


if __name__ == "__main__":
    main()
