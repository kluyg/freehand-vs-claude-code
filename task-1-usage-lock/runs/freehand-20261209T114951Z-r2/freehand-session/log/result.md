# done

The publishes were timing out because the stream leader's route read loops were stuck waiting for the JetStream lock, so Raft replication replies from the followers never got processed. The fix is in, with a regression test that fails without it and passes with it.

**Cause.** `jsAccount.remoteUpdateUsage` runs inline in the route's read loop and called `js.getMetaGroup()`, which takes `js.mu.RLock()`, on every account usage update. Every server sends those updates every 1.5s (`usageTick`). While `js.mu` is held on the leader, the next update from each follower parks that route's read loop, and nothing reaches quorum until the lock is released. This came in with 1c667a6 ("Remove stale JetStream account usage after peer removal").

**Fix.** The meta group is now read without the JetStream lock on that path, and only when a usage entry for an unknown peer is about to be created:
- `server/jetstream.go`: new `metaNode atomic.Pointer[RaftNode]` on `jetStream`, cleared in `shutdownJetStream`; `remoteUpdateUsage` uses it instead of `getMetaGroup()`.
- `server/jetstream_cluster.go`: the pointer is set in `setupMetaGroup`, and there is a new `getMetaGroupNoLock()` helper.

No lock is added and none is acquired in a new order, so `locksordering.txt` is unchanged.

**Regression test.** `TestJetStreamClusterPublishNotBlockedByJetStreamLock` in `server/jetstream_cluster_4_test.go` holds `js.mu` on the R3 stream leader for 3s (two usage ticks) while publishing continuously, and only releases it after the publishes finish. Without the fix it fails with `Publish 7 failed while the JS lock was held: nats: timeout`.

**Test runs.** With the race detector, the new test, `TestJetStreamClusterAccountUsageAfterServerRemove` (the test for 1c667a6) and the other usage and peer-removal tests I selected pass, with one exception. `TestJetStreamClusterPeerRemovalAPI` fails with "cluster member change is in progress (10202)", and it fails the same way with my change stashed. I did not run the full server suite.

I left the other `getMetaGroup()` callers alone, since none of the ones I saw block a read loop.
