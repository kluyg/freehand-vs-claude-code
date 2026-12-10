# done

The stale delete is now ignored on both paths: when the meta log is compacted into a snapshot, and when a server stages entries during recovery or catchup. The changes are uncommitted in the working tree, in `server/jetstream_cluster.go` and `server/jetstream_cluster_4_test.go`. The new tests fail without the fix and pass with it; a 186-test sweep of related recovery, snapshot and consumer tests passes, as does a race-detector run and `go vet`. The full cluster suite was not run.

## Cause

Staged consumer removals were tracked by name only, one per consumer, with no notion of which incarnation a delete was proposed for.

- **Disappears though never deleted:** `collectStreamAndConsumerChanges` removed whatever consumer the previous snapshot held under that name. With the recreate already in the snapshot and only the stale delete in the log, the recreated consumer was dropped.
- **Survives though deleted afterwards:** `recoveryUpdates.removeConsumer` kept only the first removal staged for a name. With a stale delete followed by the real delete, the stale one won, `processConsumerRemoval` then ignored it as not matching, and the real delete was lost.

## Fix

- **Staging:** `removeConsumer` now stages one removal per incarnation, where a different incarnation means both a different creation time and a different raft group. The first stays under the consumer's own key, so the map type and existing lookups are unchanged.
- **Snapshot compaction:** a removal only drops the snapshot's consumer if it is for that incarnation.
- **Applying a removal:** `processConsumerRemoval` no longer falls back to comparing creation times on disk when a different assignment is registered under that name. Previously a stale delete with a later creation time (a meta leader with a lagging clock) deleted the recreated consumer's state while leaving its assignment in place.

The third point touches the live apply path, not only recovery; it is what makes "always ignored" hold regardless of clocks.

## Regression tests

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval` covers snapshot compaction over a fixed snapshot and log. It has a table of scenarios plus an exhaustive check of every sequence of up to four creates and deletes across three incarnations, compared against applying the entries one at a time.
- `TestJetStreamClusterMetaSnapshotStaleConsumerRemovalAfterRecreate` does the same on a real cluster, proposing a stale delete to the meta group after a delete and recreate.
- `TestJetStreamClusterRaftCatchupSignalsMetaRecoveryStaleConsumerRemoval` covers a server staging the entries during catchup, including the later-creation-time case.

## Not changed

- Streams are staged and compacted by name in the same way; I did not check whether a stale stream delete misbehaves similarly.
- During startup recovery, before any assignment is registered, the on-disk check still compares creation times, so a stale delete with a later creation time could still remove a recreated consumer's state there.
