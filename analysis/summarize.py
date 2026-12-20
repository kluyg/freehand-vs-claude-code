#!/usr/bin/env python3
"""Rebuild every number in the README and the blog post from the raw run files.

Reads   task-*/runs/<harness>-<timestamp>-r<N>/{meta.json,grade.json,events.jsonl,agent.patch,egress.log}
        task-2-*/runs/freehand-<timestamp>-w<N>/...  the follow-up runs with a 4 minute cap on waits in the prompt
        task-2-*/runs/freehand-<timestamp>-wake<N>/...  the follow-up runs on the Freehand fork (jobs and keep-alive)
        task-2-*/runs/freehand-<timestamp>-ka<N>/...  the follow-up runs on stock Freehand 0.1.6 (keep-alive only)
        and, for Freehand, freehand-session/log/journal.jsonl (per-call timing and token counts).
Writes  results/runs.csv      one row per run
        results/calls.csv     one row per model call: gap since the previous call, cache read/write
        results/summary.md    the tables used in the README and the post
        results/waitcap_runs.csv, results/waitcap_calls.csv   the same two tables for the follow-up runs
        results/wake_runs.csv, results/wake_calls.csv, results/keepalive_runs.csv, results/keepalive_calls.csv   likewise

Standard library only:  python3 analysis/summarize.py
"""
import csv
import datetime
import glob
import json
import os
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results"

# List prices for claude-fable-5-2 in USD per token, as used by both harnesses' own meters.
PRICE = {"input": 8e-6, "cache_write": 10e-6, "cache_read": 0.2e-6, "output": 40e-6}
CACHE_TTL_S = 300          # the prompt cache entry both harnesses write lasts five minutes
LONG_GAP_S = 120           # intervals between model calls longer than this count as "waiting on a command"
TASKS = {"task-1-usage-lock": "Task 1", "task-2-stale-consumer-delete": "Task 2"}


def jsonl(path):
    try:
        with open(path, errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("{"):
                    try:
                        yield json.loads(line)
                    except ValueError:
                        pass
    except OSError:
        return


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def iso(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def freehand_calls(run):
    """Per-call records from Freehand's journal: completion time and token counts."""
    calls = []
    for e in jsonl(run / "freehand-session" / "log" / "journal.jsonl"):
        if e.get("kind") == "model_call":
            read, write = e.get("cached_tokens") or 0, e.get("cache_write_tokens") or 0
            total = e.get("input_tokens") or 0
            calls.append({"t": e["ts"], "read": read, "write": write, "uncached": max(total - read - write, 0),
                          "output": e.get("output_tokens") or 0, "sleeps": False, "job_start": False,
                          "job_wait": False})
        elif e.get("kind") == "tool_call" and calls:
            # The command this model call issued. A "sleep N" in it means the model chose to wait; `fh-job` is the
            # fork's job command (github.com/kluyg/FreeHand), whose `wait` is ended by the job itself.
            args = e.get("args")
            try:
                command = (args if isinstance(args, dict) else json.loads(args or "{}")).get("command", "")
            except (ValueError, AttributeError):
                command = str(args)
            if re.search(r"\bsleep \d+", command):
                calls[-1]["sleeps"] = True
            if re.search(r"fh-job\S* start\b", command):
                calls[-1]["job_start"] = True
            if re.search(r"fh-job\S* wait\b", command):
                calls[-1]["job_wait"] = True
    return calls


def freehand_keepalives(run):
    """The fork's prompt-cache refreshes while a command ran: (sent, accepted, hits, cost)."""
    sent = [e for e in jsonl(run / "freehand-session" / "log" / "journal.jsonl") if e.get("kind") == "cache_keepalive"]
    ok = [e for e in sent if e.get("ok")]
    return len(sent), len(ok), sum(1 for e in ok if e.get("hit")), sum(e.get("cost_usd") or 0 for e in ok)


def claude_calls(run):
    """Per-call records from Claude Code's event stream: one per API message id."""
    by_id, order = {}, []
    for e in jsonl(run / "events.jsonl"):
        if e.get("type") != "assistant":
            continue
        m = e.get("message") or {}
        mid = m.get("id")
        if mid not in by_id:
            by_id[mid] = {"t": iso(e["timestamp"])}
            order.append(mid)
        by_id[mid]["u"] = m.get("usage") or {}
    calls = []
    for mid in order:
        u = by_id[mid]["u"]
        calls.append({"t": by_id[mid]["t"], "read": u.get("cache_read_input_tokens") or 0,
                      "write": u.get("cache_creation_input_tokens") or 0, "uncached": u.get("input_tokens") or 0,
                      # The stream reports output tokens before a message is complete, so this undercounts.
                      "output": u.get("output_tokens") or 0})
    return calls


def annotate(calls):
    """Add the gap since the previous call and whether the call missed the prompt cache."""
    prev = None
    for i, c in enumerate(calls):
        c["n"] = i + 1
        c["gap_s"] = round(c["t"] - prev, 1) if prev is not None else 0.0
        prev = c["t"]
        total = c["read"] + c["write"] + c["uncached"]
        c["miss"] = i > 0 and total > 20000 and c["read"] < 0.5 * total
        c["after_long_gap"] = c["gap_s"] > CACHE_TTL_S
    return calls


def patch_stats(path):
    text = Path(path).read_text(errors="replace") if Path(path).exists() else ""
    src = [0, 0]
    tst = [0, 0]
    files = []
    for part in re.split(r"(?m)^(?=diff --git )", text):
        m = re.match(r"diff --git a/(\S+)", part)
        if not m:
            continue
        files.append(m.group(1))
        added = len(re.findall(r"(?m)^\+(?!\+\+)", part))
        removed = len(re.findall(r"(?m)^-(?!--)", part))
        bucket = tst if m.group(1).endswith("_test.go") else src
        bucket[0] += added
        bucket[1] += removed
    return {"source_files": [f for f in files if not f.endswith("_test.go")], "src_added": src[0],
            "src_removed": src[1], "test_added": tst[0], "test_removed": tst[1]}


def read_run(task, run):
    harness = run.name.split("-")[0]
    meta, grade = load(run / "meta.json"), load(run / "grade.json")
    events = list(jsonl(run / "events.jsonl"))
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    calls = annotate(freehand_calls(run) if harness == "freehand" else claude_calls(run))
    if harness == "freehand":
        u = result.get("usage") or {}
        read, write, out = u.get("cached_tokens") or 0, u.get("cache_write_tokens") or 0, u.get("output_tokens") or 0
        uncached = (u.get("input_tokens") or 0) - read - write
        cost, model_calls, tool_calls = u.get("cost_usd"), u.get("model_calls"), u.get("tool_calls")
        ctx_edits = sum(1 for e in events if e.get("type") == "context_edit")
    else:
        mu = result.get("modelUsage") or {}
        read = sum(v.get("cacheReadInputTokens") or 0 for v in mu.values())
        write = sum(v.get("cacheCreationInputTokens") or 0 for v in mu.values())
        out = sum(v.get("outputTokens") or 0 for v in mu.values())
        uncached = sum(v.get("inputTokens") or 0 for v in mu.values())
        cost, model_calls = result.get("total_cost_usd"), len(calls)
        tool_calls = sum(1 for e in events if e.get("type") == "assistant"
                         for c in ((e.get("message") or {}).get("content") or [])
                         if isinstance(c, dict) and c.get("type") == "tool_use")
        ctx_edits = ""
    recomputed = uncached * PRICE["input"] + write * PRICE["cache_write"] + read * PRICE["cache_read"] + out * PRICE["output"]
    ka_sent, ka_ok, ka_hits, ka_cost = freehand_keepalives(run) if harness == "freehand" else ("", "", "", "")
    # A call after a long wait that still read its context from the cache: what writing it again would have added.
    kept = [c for c in calls if c["after_long_gap"] and not c["miss"]]
    misses = [c for c in calls if c["miss"] and c["after_long_gap"]]
    try:
        denied = sum(1 for line in (run / "egress.log").read_text(errors="replace").splitlines() if "DENIED" in line)
    except OSError:
        denied = ""
    row = {
        "task": TASKS[task], "harness": harness, "run": run.name.rsplit("-", 1)[-1], "run_dir": f"{task}/runs/{run.name}",
        "version": meta.get("harness_version", ""), "resolved": bool(grade.get("resolved")),
        "heldout_passed": grade.get("heldout_passed"), "heldout_runs": grade.get("heldout_runs"),
        "subtests_ok": grade.get("heldout_subtests_ok", ""), "subtests_total": grade.get("heldout_subtests_total", ""),
        "regression_ok": bool(grade.get("regression_ok")), "regression_tests": len(grade.get("regression_passed") or []),
        "timed_out": bool(meta.get("timed_out")), "wall_min": round(meta.get("wall_seconds", 0) / 60, 1),
        "cost_usd": round(cost or 0, 2), "cost_exact_usd": round(cost or 0, 6), "cost_recomputed_usd": round(recomputed, 2),
        "model_calls": model_calls, "tool_calls": tool_calls,
        "cache_read_tokens": read, "cache_write_tokens": write, "uncached_input_tokens": uncached, "output_tokens": out,
        "cache_write_usd": round(write * PRICE["cache_write"], 2),
        "cache_write_share": round(write * PRICE["cache_write"] / cost, 2) if cost else "",
        "waits_over_5min": sum(1 for c in calls if c["after_long_gap"]),
        "cache_misses_after_wait": len(misses),
        "cache_misses_any": sum(1 for c in calls if c["miss"]),
        "calls_with_sleep": sum(1 for c in calls if c.get("sleeps")) if harness == "freehand" else "",
        "jobs_started": sum(1 for c in calls if c.get("job_start")) if harness == "freehand" else "",
        "calls_with_job_wait": sum(1 for c in calls if c.get("job_wait")) if harness == "freehand" else "",
        "cache_keepalives": ka_sent, "cache_keepalives_ok": ka_ok, "cache_keepalive_hits": ka_hits,
        "cache_keepalive_usd": round(ka_cost, 4) if ka_cost != "" else "",
        "rewrites_avoided_usd": round(sum(c["read"] for c in kept) * (PRICE["cache_write"] - PRICE["cache_read"]), 4),
        "graded": grade.get("resolved") is not None,
        "cache_miss_usd": round(sum(c["write"] for c in misses) * PRICE["cache_write"], 4),
        # What the same tokens would have cost had those calls read them from the cache instead.
        "cache_miss_as_hit_usd": round(sum(c["write"] for c in misses) * PRICE["cache_read"], 4),
        "long_gap_min": round(sum(c["gap_s"] for c in calls if c["gap_s"] > LONG_GAP_S) / 60, 2),
        "longest_wait_s": round(max((c["gap_s"] for c in calls), default=0)),
        "context_edits": ctx_edits, "blocked_connections": denied,
        "tests_added": len(grade.get("tests_added") or []),
    }
    row.update(patch_stats(run / "agent.patch"))
    row["source_files"] = " ".join(row["source_files"])
    return row, calls


def smoke_overhead():
    """Input tokens each harness sends to answer a one-line question: its fixed prefix."""
    out = {}
    for run in sorted(glob.glob(str(ROOT / "task-1-usage-lock" / "runs" / "*-smoke"))):
        run = Path(run)
        harness = run.name.split("-")[0]
        result = next((e for e in reversed(list(jsonl(run / "events.jsonl"))) if e.get("type") == "result"), {})
        u = result.get("usage") or {}
        if harness == "freehand":
            out[harness] = (u.get("input_tokens"), u.get("cost_usd"))
        else:
            tokens = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            out[harness] = (tokens, result.get("total_cost_usd"))
    return out


def med(rows, key):
    return statistics.median(r[key] for r in rows)


def followup_runs(pattern, label, stem):
    """Read one follow-up's runs on task 2 and write its two CSV files."""
    task = "task-2-stale-consumer-delete"
    frows, fcalls = [], []
    for run in sorted((ROOT / task / "runs").glob(pattern)):
        row, calls = read_run(task, run)
        frows.append(row)
        for c in calls:
            fcalls.append({"task": row["task"], "harness": label, "run": row["run"], "call": c["n"],
                           "gap_since_previous_call_s": c["gap_s"], "cache_read_tokens": c["read"],
                           "cache_write_tokens": c["write"], "uncached_input_tokens": c["uncached"],
                           "after_wait_over_5min": c["after_long_gap"], "cache_miss": c["miss"],
                           "job_wait": c.get("job_wait", False)})
    for name_, data in ((f"{stem}_runs.csv", frows), (f"{stem}_calls.csv", fcalls)):
        if data:
            with open(OUT / name_, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(data[0]))
                w.writeheader()
                w.writerows(data)
    return frows


def resolved_text(g):
    graded = [r for r in g if r["graded"]]
    pending = len(g) - len(graded)
    return f"{sum(r['resolved'] for r in graded)} of {len(graded)}" + (f" ({pending} not graded)" if pending else "")


def wait_table(g):
    """One row per run: how the model waited, what the cache did, and what the keep-alives cost."""
    def tot(key):
        return sum(r[key] for r in g)

    md = ["| Run | Resolved | Time (min) | Cost ($) | Model calls | Jobs started | Calls waiting on a job | Calls that sleep "
          "| Longest gap (s) | Gaps > 5 min | Cache misses | Keep-alives sent / hit | Keep-alive cost ($) "
          "| Rewrites avoided ($) |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in g:
        md.append(f"| {r['run']} | {'yes' if r['resolved'] else 'no' if r['graded'] else 'not graded'} "
                  f"| {r['wall_min']} | {r['cost_usd']:.2f} | {r['model_calls']} | {r['jobs_started']} "
                  f"| {r['calls_with_job_wait']} | {r['calls_with_sleep']} | {r['longest_wait_s']} "
                  f"| {r['waits_over_5min']} | {r['cache_misses_any']} "
                  f"| {r['cache_keepalives']} / {r['cache_keepalive_hits']} | {r['cache_keepalive_usd']:.2f} "
                  f"| {r['rewrites_avoided_usd']:.2f} |")
    md += [f"| **Total** | {resolved_text(g)} | {tot('wall_min'):.1f} | {tot('cost_exact_usd'):.2f} "
           f"| {tot('model_calls')} | {tot('jobs_started')} | {tot('calls_with_job_wait')} "
           f"| {tot('calls_with_sleep')} | {max(r['longest_wait_s'] for r in g)} "
           f"| {tot('waits_over_5min')} | {tot('cache_misses_any')} "
           f"| {tot('cache_keepalives')} / {tot('cache_keepalive_hits')} "
           f"| {tot('cache_keepalive_usd'):.2f} | {tot('rewrites_avoided_usd'):.2f} |", ""]
    return md


def waitcap_section(rows, totals):
    """Follow-ups on task 2: Freehand with a prompt paragraph capping waits at 4 minutes, a fork of Freehand that
    wakes the model when a job ends and keeps the prompt cache warm while a command runs, and stock Freehand 0.1.6,
    which took the keep-alive upstream and has no job command."""
    wrows = followup_runs("freehand-*-w[0-9]*", "freehand-waitcap", "waitcap")
    krows = followup_runs("freehand-*-wake[0-9]*", "freehand-fork", "wake")
    arows = followup_runs("freehand-*-ka[0-9]*", "freehand-0.1.6", "keepalive")
    if not wrows:
        return []
    groups = [("Freehand, original prompt", [r for r in rows if r["task"] == "Task 2" and r["harness"] == "freehand"]),
              ("Freehand, 4 minute cap on waits", wrows)]
    if krows:
        groups.append(("Freehand fork: jobs and cache keep-alive", krows))
    if arows:
        groups.append(("Freehand 0.1.6: cache keep-alive only", arows))
    groups.append(("Claude Code, original prompt", [r for r in rows if r["task"] == "Task 2" and r["harness"] == "claude"]))
    md = ["## Follow-ups on task 2", "",
          "Same task, model and settings in every row. \"4 minute cap\": the prompt gains one paragraph "
          "(`task/prompt_waitcap.md`) telling the model to keep any single wait under 4 minutes and poll a background "
          "job instead. \"Fork\": the original prompt, run in an image whose Freehand is "
          "github.com/kluyg/FreeHand (branch wake-on-job-exit, based on 0.1.5; the first two Freehand rows are 0.1.4). "
          "\"0.1.6\": the original prompt, run in an image whose Freehand is the stock PyPI release 0.1.6, the first "
          "with the keep-alive (upstream #715); it has no job command. "
          "The follow-ups were run hours or days after the originals and were not interleaved with them.", "",
          "| Runs | Resolved | Time per run (min) | Cost per run ($) | Total time (min) | Total cost ($) | Longest gap between calls (s) "
          "| Gaps > 5 min | Cache misses | Time in gaps > 2 min (min) | Model calls | Output tokens |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for label, g in groups:
        md.append(f"| {label} | {resolved_text(g)} | {', '.join(str(r['wall_min']) for r in g)} "
                  f"| {', '.join(format(r['cost_usd'], '.2f') for r in g)} | {sum(r['wall_min'] for r in g):.1f} "
                  f"| {sum(r['cost_exact_usd'] for r in g):.2f} | {max(r['longest_wait_s'] for r in g)} "
                  f"| {sum(r['waits_over_5min'] for r in g)} | {sum(r['cache_misses_any'] for r in g)} "
                  f"| {sum(r['long_gap_min'] for r in g):.1f} | {sum(r['model_calls'] for r in g)} "
                  f"| {sum(r['output_tokens'] for r in g):,} |")
    orig = groups[0][1]
    predicted = sum(r["cost_exact_usd"] - r["cache_miss_usd"] + r["cache_miss_as_hit_usd"] for r in orig)
    measured = sum(r["cost_exact_usd"] for r in wrows)
    md += ["", f"The arithmetic above predicted ${predicted:.2f} for Freehand's three task 2 runs had their long waits hit the "
               f"cache. The runs with the cap cost ${measured:.2f}"
               + (f", the runs with the fork ${sum(r['cost_exact_usd'] for r in krows):.2f}" if krows else "")
               + (f", the runs on Freehand 0.1.6 ${sum(r['cost_exact_usd'] for r in arows):.2f}" if arows else "")
               + ".", ""]

    def tot(g, key):
        return sum(r[key] for r in g)

    miss = tot(orig, "cache_miss_usd")
    parts = [
        ("Cache rewrites after long waits", -miss),
        ("Output tokens", (tot(wrows, "output_tokens") - tot(orig, "output_tokens")) * PRICE["output"]),
        ("Cache reads", (tot(wrows, "cache_read_tokens") - tot(orig, "cache_read_tokens")) * PRICE["cache_read"]),
        ("Other cache writes", tot(wrows, "cache_write_tokens") * PRICE["cache_write"]
         - (tot(orig, "cache_write_tokens") * PRICE["cache_write"] - miss)),
        ("Uncached input", (tot(wrows, "uncached_input_tokens") - tot(orig, "uncached_input_tokens")) * PRICE["input"]),
    ]
    md += ["### The 4 minute cap: why the saving was smaller than predicted", "",
           "Change in Freehand's task 2 bill, capped runs minus original runs, by line item:", "",
           "| Line item | Change ($) |", "|---|---|"]
    md += [f"| {label} | {value:+.2f} |" for label, value in parts]
    md += [f"| **Net** | **{sum(v for _, v in parts):+.2f}** |", "",
           "| Runs | Model calls | Calls whose command sleeps | Test lines added per run | Source lines added per run |",
           "|---|---|---|---|---|"]
    for label, g in groups[:-1]:
        md.append(f"| {label} | {tot(g, 'model_calls')} | {tot(g, 'calls_with_sleep')} "
                  f"| {', '.join(str(r['test_added']) for r in g)} | {', '.join(str(r['src_added']) for r in g)} |")
    md.append("")
    if krows:
        md += ["### The fork: how it waited, and what keeping the cache warm cost", "",
               "The model starts a long command with `fh-job start` and blocks in `fh-job wait`, which returns when the "
               "job exits. While any command runs, the harness re-reads the prompt cache every 240 seconds "
               "(a keep-alive). \"Rewrites avoided\" prices the context each call after a wait of more than 5 minutes "
               "read from the cache at the difference between a cache write and a cache read.", ""]
        md += wait_table(krows)
    if arows:
        md += ["### Freehand 0.1.6: the keep-alive without the job command", "",
               "Stock Freehand 0.1.6 re-reads the prompt cache every 240 seconds while a command runs, and gives the "
               "model nothing new: the system prompt and the bash tool are those of 0.1.5. Any wait is the model's "
               "own `sleep` or a long foreground command. Columns as in the table above.", ""]
        md += wait_table(arows)
    return md


def main():
    OUT.mkdir(exist_ok=True)
    rows, call_rows = [], []
    for task in TASKS:
        for run in sorted((ROOT / task / "runs").glob("*-r[0-9]*")):
            row, calls = read_run(task, run)
            rows.append(row)
            for c in calls:
                call_rows.append({"task": row["task"], "harness": row["harness"], "run": row["run"], "call": c["n"],
                                  "gap_since_previous_call_s": c["gap_s"], "cache_read_tokens": c["read"],
                                  "cache_write_tokens": c["write"], "uncached_input_tokens": c["uncached"],
                                  "after_wait_over_5min": c["after_long_gap"], "cache_miss": c["miss"]})
    rows.sort(key=lambda r: (r["task"], r["harness"], r["run"]))
    with open(OUT / "runs.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(OUT / "calls.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(call_rows[0]))
        w.writeheader()
        w.writerows(call_rows)

    name = {"freehand": "Freehand", "claude": "Claude Code"}
    md = ["# Results", "", "Generated by `analysis/summarize.py` from the files under `task-*/runs/`.", "",
          "## Every run", "",
          "| Task | Harness | Run | Resolved | Time (min) | Cost ($) | Model calls | Waits > 5 min | Cache misses after a wait | Cost of those misses ($) | Cache writes, share of cost | Source lines | Test lines |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['task']} | {name[r['harness']]} | {r['run']} | {'yes' if r['resolved'] else 'no'} | {r['wall_min']} "
                  f"| {r['cost_usd']:.2f} | {r['model_calls']} | {r['waits_over_5min']} | {r['cache_misses_after_wait']} "
                  f"| {r['cache_miss_usd']:.2f} | {round(100 * r['cache_write_share'])}% | +{r['src_added']}/-{r['src_removed']} "
                  f"| +{r['test_added']}/-{r['test_removed']} |")
    md += ["", "## By task and harness", "",
           "| Task | Harness | Resolved | Median time (min) | Median cost ($) | Total time (min) | Total cost ($) | Time range (min) |",
           "|---|---|---|---|---|---|---|---|"]
    for task in TASKS.values():
        for h in ("freehand", "claude"):
            g = [r for r in rows if r["task"] == task and r["harness"] == h]
            md.append(f"| {task} | {name[h]} | {sum(r['resolved'] for r in g)} of {len(g)} | {med(g, 'wall_min')} | {med(g, 'cost_usd'):.2f} "
                      f"| {sum(r['wall_min'] for r in g):.1f} | {sum(r['cost_exact_usd'] for r in g):.2f} "
                      f"| {min(r['wall_min'] for r in g)} to {max(r['wall_min'] for r in g)} |")
    md += ["", "## Both tasks combined", "",
           "| Harness | Resolved | Total time (min) | Total cost ($) | Waits > 5 min | Cache misses after a wait | Cost of those rewrites ($) | Cost had those calls hit the cache ($) |",
           "|---|---|---|---|---|---|---|---|"]
    totals = {}
    for h in ("freehand", "claude"):
        g = [r for r in rows if r["harness"] == h]
        t = {"time": sum(r["wall_min"] for r in g), "cost": sum(r["cost_exact_usd"] for r in g),
             "miss": sum(r["cache_miss_usd"] for r in g), "as_hit": sum(r["cache_miss_as_hit_usd"] for r in g),
             "calls": sum(r["model_calls"] for r in g), "long_gap": sum(r["long_gap_min"] for r in g)}
        t["if_hit"] = t["cost"] - t["miss"] + t["as_hit"]
        totals[h] = t
        md.append(f"| {name[h]} | {sum(r['resolved'] for r in g)} of {len(g)} | {t['time']:.1f} | {t['cost']:.2f} "
                  f"| {sum(r['waits_over_5min'] for r in g)} | {sum(r['cache_misses_after_wait'] for r in g)} "
                  f"| {t['miss']:.2f} | {t['if_hit']:.2f} |")
    f, c = totals["freehand"], totals["claude"]
    md += ["", f"Freehand took {100 * (f['time'] / c['time'] - 1):.0f}% more wall time and cost "
               f"{100 * (f['cost'] / c['cost'] - 1):.0f}% more than Claude Code across the 12 runs.",
           "",
           f"Had the calls after long waits read the cache instead of rewriting it, Freehand would have cost "
           f"{100 * (1 - f['if_hit'] / c['if_hit']):.0f}% less than Claude Code. That is arithmetic on the logs, not a run.",
           "",
           "## Where the time went", "",
           f"A long gap is an interval of more than {LONG_GAP_S} seconds between two consecutive model calls: "
           "in practice a command running, though a slow model response would count too.", "",
           "| Harness | Total time (min) | In long gaps (min) | Everything else (min) | Model calls | Cost per call, had every wait hit the cache ($) |",
           "|---|---|---|---|---|---|"]
    for h in ("freehand", "claude"):
        t = totals[h]
        md.append(f"| {name[h]} | {t['time']:.1f} | {t['long_gap']:.1f} | {t['time'] - t['long_gap']:.1f} | {t['calls']} "
                  f"| {t['if_hit'] / t['calls']:.3f} |")
    md.append("")
    smoke = smoke_overhead()
    if smoke:
        md += ["## Fixed overhead per session", "",
               "Input tokens sent to answer a one-line question (the smoke test), before any work:", "",
               "| Harness | Input tokens | Cost of that call ($) |", "|---|---|---|"]
        for h in ("freehand", "claude"):
            if h in smoke:
                md.append(f"| {name[h]} | {smoke[h][0]:,} | {smoke[h][1]:.3f} |")
        md.append("")
    md += waitcap_section(rows, totals)
    worst = max(abs(r["cost_exact_usd"] - r["cost_recomputed_usd"]) for r in rows)
    md += ["## Checks", "",
           f"- Each harness's reported cost matches a recomputation from its token counts at the list prices above "
           f"(largest difference across the 12 runs: ${worst:.2f}).",
           f"- Connections blocked by the network lock, all runs: {sum(r['blocked_connections'] or 0 for r in rows)}.",
           f"- Runs that hit the 60 minute cap: {sum(r['timed_out'] for r in rows)}.",
           f"- Freehand context edits, all runs: {sum(r['context_edits'] or 0 for r in rows if r['harness'] == 'freehand')}.", ""]
    (OUT / "summary.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
