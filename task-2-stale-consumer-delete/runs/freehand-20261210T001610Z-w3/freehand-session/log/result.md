# done

A stale delete of the earlier consumer is now ignored on every path, and a later real delete of the recreated consumer is no longer lost. The changes are uncommitted in the working tree.

## Cause

Both symptoms came from how consumer removals in the meta log are replayed in `server/jetstream_cluster.go`:

- **Disappears from the snapshot:** `collectStreamAndConsumerChanges` replays the log onto the last snapshot and deleted a consumer for any removal with that name. A stale delete of the earlier consumer therefore dropped the recreated one from the new snapshot.
- **Survives a later delete:** `recoveryUpdates.removeConsumer` kept only the first removal staged per consumer name. If the stale delete came first, the real delete of the recreated consumer was thrown away, and the stale one was then ignored when applied.

## Fix

- **One matching rule:** a new helper, `isRemovalOf`, decides whether a removal is for a given consumer (same raft group, or same non-zero creation time). Live removal, staging and snapshot replay all use it.
- **Snapshot replay:** only deletes a consumer the removal is actually for.
- **Staging:** keeps one removal per distinct consumer instead of only the first, and only cancels a staged add when the removal is for it.
- **Live removal (beyond the two symptoms):** `processConsumerRemoval` no longer falls through to the on-disk check when it holds an assignment the removal isn't for. Without this, a stale delete carrying a later creation time (clock skew between servers) deleted the running consumer from under its assignment.

One thing you might trip over: when removals for two different consumers of the same name are staged, the inner `removeConsumers` map now has two entries for that name. The first sits under the usual key, the other under that key plus a space and the raft group name.

## Tests

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval` (`jetstream_cluster_4_test.go`): a table of 23 log sequences replayed into a snapshot.
- `TestJetStreamClusterMetaRecoveryStaleConsumerRemoval` (same file): staged recovery on a live server — stale delete alone, stale delete with a later creation time, then stale delete followed by the real one.
- `TestJetStreamClusterRaftCatchupSignalsMetaRecoveryStaleConsumerRemovalThenRemoved` (`jetstream_cluster_1_test.go`): the same stale-then-real sequence through the real catchup flow.

The first two fail without the fix and pass with it; I did not run the catchup test against the unfixed code.

I did not run the full server suite. A sweep of 147 related meta/recovery/snapshot/catchup cluster tests passed. A second sweep of the consumer-related cluster tests had one failure, `TestJetStreamClusterConsumerPauseViaEndpoint`, which also fails intermittently on the unmodified code (3 of 12 runs).
