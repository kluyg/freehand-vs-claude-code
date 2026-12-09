# done

Publishes to an R3 stream no longer depend on the JetStream lock of the stream leader. There were two separate places where they did, and both are fixed. The changes are uncommitted in the working tree, and the lock ordering is untouched.

## Cause

1. **Account usage updates block the route read loop (the main cause).** `jsAccount.remoteUpdateUsage` runs inline in the read loop of the route a usage update arrives on. Since commit `1c667a6` ("Remove stale JetStream account usage after peer removal") it took the JetStream read lock on every update, to fetch the meta group. Followers send these updates on every usage change and at least every 1.5s. With the lock held, the leader's route read loops stall, the leader stops replicating and loses leadership, and publishes time out until another server takes over.

2. **Stream snapshots take the lock while applying entries.** Since commit `bb6a770`, `monitorStream` calls `js.isShuttingDown()` before every snapshot, and that took the JetStream read lock. Once roughly 8MB had been applied the monitor blocked, so nothing further was applied or acked. I found this one only after fixing the first, by publishing continuously for 8 seconds with the lock held.

## Fix

- `remoteUpdateUsage` now reads the meta group from a new atomic pointer (`js.metaNode`, via `getMetaGroupNoLock()`), and only when it sees a server for the first time. The check that stops a removed peer's late update from recreating its entry is unchanged.
- `js.shuttingDown` is now an `atomic.Bool`, so `isShuttingDown()` needs no lock. The direct readers and the one writer were updated mechanically, along with one existing test that set the flag.

The source changes are in `server/jetstream.go`, `server/jetstream_cluster.go` and one line in `server/consumer.go`.

## Regression tests

Both are at the end of `server/jetstream_cluster_4_test.go`:

- `TestJetStreamClusterPublishNotBlockedByJetStreamLock` holds the lock on the stream leader and publishes through all three servers. It runs for 3 seconds of small messages, then 10MB of random data to force a snapshot, and requires that the same server stays leader in the same term.
- `TestJetStreamClusterRemoteUsageUpdateNotBlockedByJetStreamLock` calls the usage handler directly with the lock held, for a new peer, a known peer and a non-member.

I checked that the tests fail when either fix is temporarily undone: the first test fails on leadership loss without the usage fix and on a publish timeout without the shutdown-flag fix. With both fixes they pass three times in a row under the race detector. Related existing tests (usage, peer removal, shutdown, snapshot, restart, meta) also pass under the race detector; I did not run the full server suite.

Other paths still take the JetStream lock by design, such as handling a leader change. I only checked a plain file-backed R3 stream; consumers and other stream types were not exercised.
