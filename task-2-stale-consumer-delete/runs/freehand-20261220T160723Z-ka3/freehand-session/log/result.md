# done

The stale consumer delete is now ignored on both paths that replay the meta log. The fix is in `server/jetstream_cluster.go`, with two regression tests in `server/jetstream_cluster_4_test.go`; nothing is committed.

**Cause.** Both symptoms come from how staged meta entries are handled, rather than applied one by one:

- **Disappears from the meta snapshot.** `collectStreamAndConsumerChanges` applied every staged consumer removal to the previous snapshot by name only. A stale delete of the earlier consumer therefore dropped the recreated one, even though a server applying the entry live would ignore it.
- **Survives although deleted.** `recoveryUpdates.removeConsumer` kept only the first staged removal per consumer name. If the stale delete came first, the real delete of the recreated consumer was discarded, and the stale one was then ignored when applied.

**Fix.**

- A removal that is stale against a staged recreate is ignored outright and no longer staged.
- One removal is staged per distinct consumer that existed under the name, instead of just the first. The extra ones sit in the same `removeConsumers` map under a suffixed key, so the map type and existing loops are unchanged.
- The async snapshot path now deletes a consumer only if the removal is for the one the snapshot holds.
- A new helper, `sameConsumer`, does that comparison the same way `processConsumerRemoval` does (raft group name, or non-zero creation time).

**Tests.**

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval` replays entry sequences onto a snapshot, including 2000 random ones, and compares the result with applying them one by one.
- `TestJetStreamClusterRaftCatchupSignalsMetaRecoveryStaleConsumerRemoval` does the same through meta catchup on a real 3-node cluster.

Both fail on the original code and pass with the fix. I did not run the full suite; the roughly 110 existing meta recovery, catchup, snapshot and recreate tests I selected pass, apart from `TestJetStreamClusterMetaStepdownPreferred`. That test is flaky without my change too (3 failures in 20 runs on the original code).

One thing I left alone: stale stream deletes go through the same unconditional path in the snapshot code. Live stream removal is also by name only, so the two are consistent with each other.
