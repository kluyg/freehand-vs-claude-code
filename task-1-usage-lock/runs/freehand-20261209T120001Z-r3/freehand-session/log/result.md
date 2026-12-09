# done

Publishes to an R3 stream no longer time out while the stream leader's JetStream lock is held; the fix and a regression test are in the working tree, uncommitted.

**Cause.** `jsAccount.remoteUpdateUsage` (`server/jetstream.go`) handles the account usage updates every server sends at least every 1.5s. It runs inline in the route's read loop, and it called `js.getMetaGroup()`, which takes the JetStream read lock on every update. While that lock was held, both route read loops on the leader blocked there. Those routes also carry the followers' Raft replies, so the leader could not reach quorum, nothing committed, and publishes timed out. The publish path itself never takes the lock, as you expected.

**Fix.** `remoteUpdateUsage` now calls a new `js.getMetaGroupNoLock()` (`server/jetstream_cluster.go`), which fetches the meta Raft node from the server's Raft node registry instead of going through the JetStream lock. The membership check for new entries is unchanged and still runs under `usageMu` as before. Lock ordering is untouched and `locksordering.txt` needs no change.

**Regression test.** `TestJetStreamClusterPublishNotBlockedByJetStreamLock` in `server/jetstream_cluster_4_test.go` holds the leader's JetStream lock and:
- publishes continuously across two usage ticks;
- drops the followers' usage entries and checks they are recreated while the lock is still held;
- publishes once more.

It fails with `nats: timeout` when the fix is reverted and passes with it, including under `-race` and on four repeated runs. The existing usage, limits and peer-removal cluster tests I ran alongside it also pass under `-race`; I did not run the full server suite.

With the fix in place, a 40-second run under the held lock left only background goroutines (statsz heartbeats, the orphan check) waiting on it, none on the publish path.
