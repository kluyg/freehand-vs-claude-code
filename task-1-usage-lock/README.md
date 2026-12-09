# Task 1: usage updates stall the route read loop

A lock-contention bug in NATS server, fixed upstream on 2026-12-01 in commit
[`2f74b65`](https://github.com/nats-io/nats-server/commit/2f74b65a24a740756a2fe53f1b059df1d9ebb437)
("Remote usage updates stalling route read loop on JS lock"). Both harnesses start from its parent,
`9f1b6fc`. The upstream fix is 9 lines in `server/jetstream.go`.

## The prompt

> In a 3-node JetStream cluster, publishes to an R3 stream time out while the JetStream lock on the
> stream leader is held for a few seconds, even though they should not need that lock. Find the cause,
> fix it without changing lock ordering, and add a regression test.

Both harnesses get exactly this text (`task/prompt.md`) and nothing else.

## Grading

- **Held-out test:** the upstream regression test, renamed (`grader/zz_heldout_test.go`). It fails on
  the parent commit and passes with the upstream fix. A run is graded on 3 repeats.
- **Regression set:** 4 existing tests around the changed function (`grader/regression_tests.txt`).
- **Resolved** means the held-out test passed 3 of 3 and every regression test passed.

`grader/` is mounted only into the grading container, never into the agent's.

## Run it

Linux, or WSL with the repo on the Linux filesystem:

```bash
./scripts/build.sh        # builds the two images; needs the network
./scripts/verify.sh       # free: proves the test, the grader and the network lock work
export ANTHROPIC_API_KEY=...
./scripts/smoke.sh        # a few cents: one trivial question to each harness
./scripts/run_all.sh      # 3 runs per harness, alternating order, graded as they finish
python3 scripts/report.py
```

If the repo sits on the Windows side (`/mnt/c/...`), use `go.sh` instead; it copies the kit into your
WSL home first, because Docker bind mounts behave better there.

Settings are in `config.env`: model, effort, time cap, versions, the NATS commit, and the hosts the
network lock allows.

## What is in `runs/`

One folder per run. `freehand-*-smoke` and `claude-*-smoke` are the one-question smoke tests.

| File | What it is |
|---|---|
| `agent.patch` | every Go source change the agent made |
| `grade.json` | held-out result, regression tests, patch size, tests the agent added |
| `meta.json` | harness version, wall-clock seconds, exit code, whether the time cap hit |
| `events.jsonl` | the harness's own event stream: every model call, tool call and result |
| `egress.log` | every connection the container attempted through the proxy |
| `freehand-session/` | Freehand only: its transcript, its system prompt, and a per-call journal with token counts and timestamps |
| `grade_*.log` | raw build and test output from grading |
