# Task 2: a stale delete removes the wrong consumer

A JetStream meta-recovery bug in NATS server, fixed upstream on 2026-12-02 in commit
[`09192f9`](https://github.com/nats-io/nats-server/commit/09192f93d81d93d75819d96f523cb6d0efadc894)
("Async meta snapshot drops recreated consumer after stale delete"). Both harnesses start from its
parent, `eb880ab`. The upstream fix adds 27 lines and removes 14 in `server/jetstream_cluster.go`,
across one helper and three call sites.

It is harder than task 1 because the bug shows up in two opposite ways on different code paths
(recovery, catch-up, snapshot building), so a fix for one path can leave the others broken.

## The prompt

> In a JetStream cluster, delete a consumer and recreate it under the same name. If the meta log then
> also carries a stale delete for the earlier consumer, the recreated consumer can end up in the wrong
> state: sometimes it disappears from the meta snapshot although it was never deleted, and sometimes
> it survives although it was deleted afterwards. A stale delete of the earlier consumer must always
> be ignored. Find the cause, fix it, and add a regression test.

## Grading

- **Held-out test:** the upstream regression test, renamed (`grader/zz_heldout_test.go`). It has 12
  subtests: 4 paths (recovery, catch-up, catch-up from a snapshot, async snapshot) times 3 orderings.
  On the parent commit 9 pass and 3 fail. A run is graded on 3 repeats.
- **Regression set:** 26 existing tests on meta recovery, snapshots and recreated streams and
  consumers. A test that fails once is retried twice and counts as failed only if it never passes.
- **Resolved** means all 12 subtests passed in each of the 3 repeats and every regression test passed.
- `grade.json` lists the subtests that fail, so a fix for one path but not the others is visible.

### Two changes to the upstream test

The upstream test installs a snapshot by hand and assumes the server's own snapshot after recovery has
already finished. On a slow disk (Docker on WSL2, in my case) it has not, and the call fails with
`raft: snapshot is already in progress`. The first verification run caught this: the upstream fix
passed only 9 of 12 subtests. The held-out copy therefore retries the two snapshot calls for up to 10
seconds, and its other waits are 10 seconds instead of 2. Neither change alters what is asserted.

### One limit

The test is white-box: it drives internal functions and data structures (`recoveryUpdates`,
`applyMetaEntries`, `collectStreamAndConsumerChanges`). A correct fix that renamed those would fail to
compile against it and be graded `build_failed`. None of the six runs did.

## Run it

Same commands as task 1: `./scripts/build.sh`, `./scripts/verify.sh`, export a key, then
`./scripts/run_all.sh`. `go.sh` is the helper for a repo on the Windows side of WSL. The layout of
`runs/` is the same too.

The grading scripts here (`scripts/grade_in_container.sh`, `scripts/verify.sh`, `scripts/report.py`)
are a later version than task 1's: they read the test name from `grader/heldout_name.txt`, count
subtests, and retry flaky regression tests.

## Follow-up: a 4 minute cap on waits

`task/prompt_waitcap.md` is the same prompt plus one paragraph telling the model to keep any single
wait under 4 minutes and poll a background job instead. `./scripts/run_waitcap.sh` runs Freehand three
times with it (`go.sh waitcap` from the Windows side). Those runs are labelled `w1` to `w3` so the
analysis keeps them apart from the original `r1` to `r3`.

Result: all three resolved the bug with no wait over 227 seconds and no cache miss, for $12.91 in
total against $14.18 for the original three. See the top-level README and `results/summary.md`.

## Second follow-up: a Freehand that wakes the model

`docker/Dockerfile.wake` layers a fork of Freehand ([kluyg/FreeHand](https://github.com/kluyg/FreeHand/tree/wake-on-job-exit),
pinned in `config.env`) on top of the image the original runs used. The fork gives the model
`fh-job start` and `fh-job wait`, so a job's exit ends the wait instead of a guessed `sleep`, and it
refreshes the prompt cache while any command runs. `./scripts/build_wake.sh` builds the image
(`go.sh wake-setup`), and `./scripts/run_wake.sh` runs Freehand three times in it with the original
prompt (`go.sh wake`). Runs are labelled `wake1` to `wake3`. Note that the fork is based on Freehand
0.1.5 and the original runs used 0.1.4.

Result: all three resolved the bug, with no `sleep`, no cache miss, and waits of up to 18 minutes
in `fh-job wait`. Total cost $11.85 against $14.18 for the original three and $11.76 for Claude
Code. See the top-level README and `results/summary.md`.
