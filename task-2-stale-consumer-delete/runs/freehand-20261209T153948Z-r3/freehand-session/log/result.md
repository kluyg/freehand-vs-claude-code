# done

The fix is in `server/jetstream_cluster.go` and the regression tests are in `server/jetstream_cluster_4_test.go`; nothing is committed. Both new tests fail on the old code and pass now, and a broader run of the related cluster tests (about 11 minutes) passes.

## Cause

Two separate defects, both in how staged meta entries are collapsed before being applied:

- **Consumer disappears from the snapshot.** `collectStreamAndConsumerChanges` applied every staged removal with `delete(sa.consumers, ca.Name)`, by name only. If the previous snapshot already held the recreated consumer and the log then carried a stale delete of the earlier one, the recreate was dropped. I confirmed this on a real 3-node cluster: the installed snapshot held 0 consumers before the fix and 1 after.
- **Consumer survives a later delete.** `recoveryUpdates.removeConsumer` kept only the first staged removal per name. When a stale delete came first and the real delete of the recreate followed, the real one was thrown away. On recovery or catchup, `processConsumerRemoval` then saw only the stale delete, ignored it, and the consumer stayed.

## Fix

- `removeConsumer` now drops a removal outright when a different consumer of that name is already staged. Otherwise it keeps one removal per distinct consumer that used the name, rather than one per name.
- `collectStreamAndConsumerChanges` only deletes a consumer from the snapshot when the removal is for that same consumer.
- The "is this a recreate" check (different creation time and different raft group) is now one helper, `consumerAssignment.recreatedAs`, also used by `applyMetaSnapshot`.

Extra removals for the same name are stored in the existing `removeConsumers` map under the name plus a numeric suffix (consumer names cannot contain a space). I did that so the map type and the existing apply loops stay unchanged.

## Tests

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval` builds a snapshot from a base snapshot plus a log and compares it with applying the entries one by one. It has 14 named cases and an exhaustive walk over every log a meta leader could produce up to 6 entries, with stale deletes in between.
- `TestJetStreamClusterMetaRecoveryStaleConsumerRemovalThenRemoval` runs on a real cluster that already holds the recreated consumer. It checks that a stale delete alone keeps it, and a stale delete followed by the real delete removes it.

One case is not covered: a log that assigns a new consumer over an existing different one without a delete in between, then deletes the new one. The meta leader does not produce that sequence, so I left it.
