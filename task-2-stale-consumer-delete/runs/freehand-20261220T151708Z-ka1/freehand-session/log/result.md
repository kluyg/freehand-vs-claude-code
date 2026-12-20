# done

A stale delete of the earlier consumer is now ignored both when the meta snapshot is built from the log and when staged changes are applied after recovery or catchup. The new regression tests fail on the old code and pass with the fix.

## Cause

Both problems were in how consumer removals are staged in `recoveryUpdates` (`server/jetstream_cluster.go`):

- **Disappears from the snapshot:** `collectStreamAndConsumerChanges` deleted the consumer by name for any staged removal. It never checked which consumer the removal was for, so a stale delete of the earlier one dropped the recreate.
- **Survives a later delete:** `removeConsumer` kept only the first staged removal per consumer name. If the stale delete came first, the real delete of the recreated consumer was discarded. The stale one was then ignored when applied, so the consumer stayed.

## Fix

- `removeConsumer` now stages one removal per distinct consumer seen under a name, instead of one per name. Each is checked against what the server actually holds when applied, so order no longer matters.
- `collectStreamAndConsumerChanges` only deletes a consumer from the snapshot if the removal is for that consumer.
- The "is this a recreate" check (creation time and raft group both differ) is now one helper, `isRecreate`, shared by these paths and the snapshot diff.

`processConsumerRemoval` is unchanged. Its match check still differs slightly from `isRecreate` when a group is nil or creation times are zero; existing tests pin both behaviours, so I left them.

The `removeConsumers` field keeps its type. Extra removals for the same name sit in the same inner map under a longer key, so that map can now hold more than one entry per consumer name.

## Tests

Three tests added to `server/jetstream_cluster_4_test.go`:

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval`: 17 log sequences through the snapshot builder, covering stale deletes before and after recreates, updates, group renames and real deletes.
- `TestJetStreamClusterMetaRecoveryStaleConsumerRemovalKeepsSnapshotRemoval`: a stale removal staged first, then a snapshot that removes the consumer we hold.
- `TestJetStreamClusterRaftCatchupSignalsMetaRecoveryStaleConsumerRemoval`: a real three-server cluster catching up on a stale delete plus the real delete, in both orders.

I also ran every server test matching `Meta|RaftCatchupSignals|Recover|Recreate|ConsumerRemoval|Orphan|Snapshot`, not the full suite. The only failure was `TestFileStoreAgeLimitRecovery`, a filestore test that passed when rerun on its own.
