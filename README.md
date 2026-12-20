# freehand-vs-claude-code

Companion data and code for the blog post
[Don't sleep on it: Freehand vs Claude Code on two real bug fixes](https://strebkov.dev/posts/freehand-vs-claude-code/).

An A/B test of two agent harnesses driving the same model, Claude Fable 5.2, on two real bug fixes in
[NATS server](https://github.com/nats-io/nats-server):

- **[Freehand](https://github.com/microsoft/FreeHand) 0.1.4**, Microsoft Research's minimal harness:
  one bash tool and a prompt of about 200 words.
- **Claude Code 2.1.337**, Anthropic's own harness, with its default prompt and tools.

Everything needed to check the numbers is here: the kit for each task, all 12 patches, the grading
output, each harness's full event stream, and the script that turns those files into the tables below.

## Result

Both harnesses fixed both bugs in every run. Freehand took 81% more wall time and cost 16% more.

| | Freehand | Claude Code |
|---|---|---|
| Bugs resolved | 6 of 6 | 6 of 6 |
| Task 1, median time and cost | 13.0 min, $2.31 | **9.5 min**, $2.51 |
| Task 2, median time and cost | 36.8 min, $4.47 | **19.9 min, $4.06** |
| Total wall time, 6 runs | 160.9 min | **89.0 min** |
| Total cost, 6 runs | $22.21 | **$19.18** |
| Waits over 5 minutes between model calls | 7 | 1 |
| Cost of the cache rewrites that followed them | $6.68 | $1.08 |
| Total cost had those calls hit the cache instead | **$15.67** | $18.13 |
| Time in gaps over 2 minutes between model calls | 97.7 min | 34.0 min |
| Time outside those gaps | 63.2 min | 55.0 min |

The cost gap comes from one mechanism. The prompt cache both harnesses write expires after five
minutes. Freehand's model launched long test sweeps and slept through them, 7 to 14 minutes at a time.
Every call that followed a wait over five minutes missed the cache and paid to rewrite the whole
conversation, about $1 each time. Across the 12 runs there were 8 such calls and all 8 missed; 7 calls
followed waits of 200 to 300 seconds and all 7 hit.

![Wall-clock time of every run](results/charts/run_times.svg)

![Cost of every run, with the part spent on cache rewrites after long waits](results/charts/run_costs.svg)

Full tables: [results/summary.md](results/summary.md). Per-run data: [results/runs.csv](results/runs.csv).
Per-call data (gap since the previous call, cache read and write): [results/calls.csv](results/calls.csv).

## Follow-up: does capping the waits recover the money?

The table above says Freehand would have cost $15.67 had its long waits hit the cache. That is
arithmetic, so I tested it on task 2: the same three Freehand runs with one paragraph added to the
prompt telling the model to keep any single wait under 4 minutes and poll a background job instead.

| Task 2, three runs each | Freehand, original | Freehand, 4 minute cap | Claude Code |
|---|---|---|---|
| Bugs resolved | 3 of 3 | 3 of 3 | 3 of 3 |
| Longest gap between model calls | 851 s | 227 s | 686 s |
| Cache misses | 6 | 0 | 1 |
| Total cost | $14.18 | $12.91 | **$11.76** |
| Cost per run | $6.96, $2.75, $4.47 | $4.30, $4.08, $4.53 | $2.95, $4.06, $4.74 |
| Total wall time | 106.1 min | 103.2 min | **59.9 min** |
| Model calls | 83 | 123 | 90 |
| Output tokens | 127,900 | 188,232 | 145,813 |

The model obeyed the cap and the cache misses disappeared. The bill fell 9%, not the 39% the
arithmetic predicted ($8.71). The cap bought predictability (every run between $4.08 and $4.53)
more than savings, and it did nothing for wall time. Freehand with the cap still cost 10% more than
Claude Code on this task.

### The added prompt paragraph

> One working rule: never let a single command block for more than 4 minutes. If something takes
> longer, such as a broad test sweep, start it in the background with its output going to a log
> file, and check on it with short commands at least every 4 minutes until it finishes. The API's
> prompt cache expires after 5 minutes without a call, and the next call after that is billed for
> the whole conversation again.

The full prompt is `task-2-stale-consumer-delete/task/prompt_waitcap.md`.

### Why the saving was smaller than predicted

The misses went away, and more work took their place. Change in Freehand's task 2 bill, capped runs
minus original runs:

| Line item | Change |
|---|---|
| Cache rewrites after long waits | -$5.58 |
| Output tokens (60,332 more) | +$2.41 |
| Cache reads (40 more calls, each reading the whole conversation) | +$1.04 |
| Other cache writes | +$0.86 |
| **Net** | **-$1.26** |

Polling explains part of the extra work, not all of it:

| | Freehand, original | Freehand, 4 minute cap |
|---|---|---|
| Model calls | 83 | 123 |
| Calls whose command contains a `sleep` | 10 | 25 |
| Test lines added per run | 279, 254, 291 | 489, 305, 331 |
| Source lines added per run | 40, 92, 33 | 61, 82, 59 |

Calls that slept account for 15 of the 40 extra calls. The rest is the model doing more: the capped
runs wrote more tests and somewhat larger patches. With three runs on each side there is no way to
tell whether the cap caused that or it is run-to-run noise.

### Caveats

- Three runs, one task. The capped runs were made about seven hours after the originals and were
  not interleaved with them.
- This tests the prompt-level fix only. A longer cache lifetime (the API sells a one-hour one, with
  writes at 2x the base input price) changes no behavior, so the arithmetic may hold better there.
  It has not been run.
- The net in the table is $1.26 and the totals differ by $1.27 because each total is rounded.

All of these numbers come from `analysis/summarize.py`; see the follow-up section of
[results/summary.md](results/summary.md), [results/waitcap_runs.csv](results/waitcap_runs.csv) and
[results/waitcap_calls.csv](results/waitcap_calls.csv).

## Second follow-up: a Freehand that wakes the model

The cap fixed the cache misses by making the model poll, and the polling cost model calls. So the
next test changed the harness instead of the prompt. [kluyg/FreeHand](https://github.com/kluyg/FreeHand/tree/wake-on-job-exit)
is a fork of Freehand with two additions:

- **Jobs that wake the model.** `fh-job start CMD` runs a command detached, and `fh-job wait` blocks
  until it exits and returns its exit code and the end of its log. The wait is ended by the job (a
  lock the kernel releases), not by a timer, so the model does not have to guess a `sleep`.
- **A prompt cache kept warm.** While any command runs, the harness re-sends the last request every
  240 seconds asking for no reply (`max_tokens: 0`). A cache read restarts the five-minute lifetime
  at the cache-read price.

Three runs on task 2 with the original prompt, in an image that differs only in Freehand
(`docker/Dockerfile.wake`):

| Task 2, three runs each | Freehand, original | Freehand, 4 minute cap | Freehand fork | Claude Code |
|---|---|---|---|---|
| Bugs resolved | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| Total cost | $14.18 | $12.91 | $11.85 | **$11.76** |
| Cost per run | $6.96, $2.75, $4.47 | $4.30, $4.08, $4.53 | $3.99, $4.30, $3.55 | $2.95, $4.06, $4.74 |
| Total wall time | 106.1 min | 103.2 min | 99.2 min | **59.9 min** |
| Model calls | 83 | 123 | 92 | 90 |
| Output tokens | 127,900 | 188,232 | 171,405 | 145,813 |
| Longest gap between model calls | 851 s | 227 s | 1,081 s | 686 s |
| Cache misses | 6 | 0 | 0 | 1 |
| Calls whose command contains a `sleep` | 10 | 25 | 0 | not counted |

What the fork's runs did:

| Run | Time | Cost | Jobs started | Waits on a job | Keep-alives sent / hit | Keep-alive cost | Rewrites avoided |
|---|---|---|---|---|---|---|---|
| wake1 | 38.5 min | $3.99 | 2 | 2 | 5 / 5 | $0.12 | $2.26 |
| wake2 | 30.7 min | $4.30 | 3 | 2 | 3 / 3 | $0.07 | $1.18 |
| wake3 | 30.0 min | $3.55 | 1 | 1 | 3 / 3 | $0.06 | $1.05 |
| **Total** | 99.2 min | $11.85 | 6 | 5 | 11 / 11 | $0.25 | $4.49 |

- The model used the job commands without being told to: the bash tool's description names them,
  and the prompt is the original one. It never ran `sleep` or `nohup`.
- It waited up to 18 minutes in one command and no call missed the cache. Eleven keep-alives cost
  $0.25. "Rewrites avoided" prices the context that each call after a wait of more than 5 minutes
  read from the cache at the difference between a cache write and a cache read.
- The bill fell 16% against the original Freehand runs and 8% against the capped runs, and ended
  level with Claude Code. It is still above the $8.71 the arithmetic predicted: the fork's runs
  wrote 34% more output tokens than the originals.
- Wall time did not move. The model still chooses broad test sweeps and waits for them; the fork
  makes the waiting cheap, not short.

Caveats: three runs, made three days after the originals and not interleaved with anything. The
fork is based on Freehand 0.1.5 and every other Freehand row here is 0.1.4, so the comparison
includes upstream's changes between those versions as well as the two additions. Run 3's grading
was interrupted when the machine slept and was finished later with `go.sh grade`; the patch and the
agent's logs are from the run itself.

To repeat it: `./scripts/build_wake.sh` then `./scripts/run_wake.sh` in the task 2 kit. The numbers
are in the fork section of [results/summary.md](results/summary.md),
[results/wake_runs.csv](results/wake_runs.csv) and [results/wake_calls.csv](results/wake_calls.csv).

## Third follow-up: the keep-alive after it went upstream

Freehand 0.1.6 ships the keep-alive ([#715](https://github.com/microsoft/FreeHand/pull/715), from
[issue #695](https://github.com/microsoft/FreeHand/issues/695)) and does not have the job command.
Three more runs on task 2 with the original prompt, in an image that differs only in Freehand
(`docker/Dockerfile.keepalive`, stock 0.1.6 from PyPI), were meant to measure the keep-alive by
itself.

| Task 2, three runs each | Freehand 0.1.4, original | Freehand fork | Freehand 0.1.6 | Claude Code |
|---|---|---|---|---|
| Bugs resolved | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| Total cost | $14.18 | $11.85 | **$9.35** | $11.76 |
| Cost per run | $6.96, $2.75, $4.47 | $3.99, $4.30, $3.55 | $2.92, $3.24, $3.19 | $2.95, $4.06, $4.74 |
| Total wall time | 106.1 min | 99.2 min | 74.6 min | **59.9 min** |
| Model calls | 83 | 92 | 85 | 90 |
| Output tokens | 127,900 | 171,405 | 136,310 | 145,813 |
| Longest gap between model calls | 851 s | 1,081 s | 293 s | 686 s |
| Gaps over 5 minutes | 6 | 4 | 0 | 1 |
| Cache misses | 6 | 0 | 0 | 1 |
| Calls whose command contains a `sleep` | 10 | 0 | 15 | not counted |
| Keep-alives sent / hit | none | 11 / 11 | 6 / 6 | none |
| Keep-alive cost | none | $0.25 | $0.11 | none |
| Rewrites avoided | none | $4.49 | $0.00 | none |

These runs are the cheapest in the repository, and the keep-alive is not why.

- **The model never waited past the cache.** In two runs its longest sleeps were 240 to 290
  seconds, each under a 300 second command timeout it set itself. In the third no command outlived
  the default 120 second timeout. In the 0.1.4 runs it slept up to 840 seconds. The system prompt,
  the task text and the bash tool definition are the same in both versions.
- **No keep-alive prevented a miss.** All six were sent 241 seconds after the previous request
  began, and in every case the next request began 244 to 292 seconds after it, inside the
  five-minute lifetime. They cost $0.11 and saved nothing here.
- **The bill is what Freehand costs when nothing misses.** $9.35 is close to the $8.71 the
  arithmetic on the original logs predicted, and each run cost about what the one original run
  without a long nap did ($2.75).

So this follow-up shows that the released keep-alive works (6 of 6 accepted and read from the
cache) and that it is cheap when it is not needed. What it saves is measured by the fork's runs,
where the model waited up to 18 minutes. Why the model chose shorter waits this time is not known
from this data: three runs, made eleven days after the originals, on a Freehand 35 commits newer
than 0.1.5.

To repeat it: `./scripts/build_keepalive.sh` then `./scripts/run_keepalive.sh` in the task 2 kit.
The numbers are in the 0.1.6 section of [results/summary.md](results/summary.md),
[results/keepalive_runs.csv](results/keepalive_runs.csv) and
[results/keepalive_calls.csv](results/keepalive_calls.csv).

## The two tasks

| | Task 1 | Task 2 |
|---|---|---|
| Folder | [task-1-usage-lock](task-1-usage-lock/) | [task-2-stale-consumer-delete](task-2-stale-consumer-delete/) |
| Upstream fix | [`2f74b65`](https://github.com/nats-io/nats-server/commit/2f74b65a24a740756a2fe53f1b059df1d9ebb437), 2026-12-01 | [`09192f9`](https://github.com/nats-io/nats-server/commit/09192f93d81d93d75819d96f523cb6d0efadc894), 2026-12-02 |
| Bug | usage updates take the JetStream lock inside a route's read loop, stalling replication | a stale consumer delete in the meta log removes or resurrects the wrong consumer |
| Size of upstream fix | 9 lines, one function | +27/-14 lines, one helper and three call sites |
| Held-out test | 1 test | 1 test with 12 subtests |
| Regression set | 4 existing tests | 26 existing tests |

Both fixes were merged after Claude Fable 5.2 was released (2026-11-09), so the model cannot have
seen them in training. Each task's README has the exact prompt and grading rules.

## How the runs were kept comparable

| Decision | Why |
|---|---|
| Same model (`claude-fable-5-2`), effort pinned to `high` | Freehand defaults to high, Claude Code to medium |
| One Docker image, fresh container per run, 4 CPUs and 8 GB | identical files, tools and warm Go build cache every time |
| Network locked to `api.anthropic.com` through a proxy | the fixes are public on GitHub; neither agent can fetch them |
| Git history ends at the buggy commit, no remote | nothing after the bug exists inside the image |
| Claude Code runs without `WebSearch` and `WebFetch` | web search runs on Anthropic's servers, so the network lock cannot stop it. This is the only change to Claude Code's defaults |
| `AGENTS.md` removed from the NATS snapshot | the harnesses load repository instruction files under different rules; removing it gives both the same information |
| 60 minute wall-clock cap, applied from outside | neither harness's own limits decide the outcome. No run hit it |
| Runs alternate which harness goes first | API speed drifts over a day |
| Grading by the upstream regression test, held out | the verdict does not depend on anyone's reading of a patch |

Machine: AMD Ryzen 7 7735HS, 24 GB RAM, Windows 11, Docker Desktop on WSL2. All 12 runs happened on
2026-12-09. Costs are each harness's own meter; both use the same list prices, and recomputing each
run's cost from its token counts reproduces the reported figure to the cent.

## Reproduce

You need Docker, Python 3 and an Anthropic API key. A full set of six runs cost me $15.46 for task 1
and $25.93 for task 2.

```bash
cd task-2-stale-consumer-delete   # or task-1-usage-lock
./scripts/build.sh                # build the images (needs the network)
./scripts/verify.sh               # free: held-out test fails before the fix, passes after; network lock holds
export ANTHROPIC_API_KEY=...
./scripts/run_all.sh              # 3 runs per harness, graded as they finish
```

To rebuild the tables and charts from the run files (standard library only):

```bash
python3 analysis/summarize.py
python3 analysis/charts.py
```

## What is not here

- **Claude Code's on-disk session files.** They embed Claude Code's full system prompt and tool
  definitions, which are Anthropic's to publish, not mine. Each run's `events.jsonl` has every
  message, tool call, tool result and token count from the same session.
- **Verification and build logs.** `verify.sh` regenerates them.

## Limits

- Two bugs from one Go repository, three runs per harness per task, one model. Treat it as a lead.
- Both tasks were solved every time, so the experiment says nothing about which harness solves more.
- The Freehand paper tested other models (GPT-6-astra, Claude Opus 5.5, Gemini 4 Carbon) on five
  benchmarks. These results do not refute its numbers; they show the numbers do not carry over to
  this setting.
- The held-out tests and reference fixes are now public in this repository, so these two tasks are
  spent for any model trained after today.
- The kit and the analysis were written by Claude Fable 5.2 in a chat session, which is the model
  under test and comes from the maker of one of the two harnesses. The grading is the upstream test
  suite, and every number above can be recomputed from the files here.

## License

Kit scripts, analysis code and documentation: MIT, see [LICENSE](LICENSE). Files derived from NATS
server are under the Apache License 2.0; [NOTICE](NOTICE) lists them.
