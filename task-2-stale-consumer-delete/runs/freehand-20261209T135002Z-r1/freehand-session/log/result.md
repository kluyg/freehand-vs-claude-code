# done

The fix is in `server/jetstream_cluster.go`, with two regression tests in `server/jetstream_cluster_4_test.go`; nothing is committed. Both new tests fail on the original code and pass with the fix, and the related existing meta-recovery, snapshot and cluster-consumer tests pass.

## Cause

Consumer removals are decided by name in places where they should be decided by which consumer they are for. There were three spots:

- **Meta snapshot building** (`collectStreamAndConsumerChanges`): a staged removal deleted whatever consumer had that name. If the last snapshot already held the recreated consumer and the log only replayed the stale delete, the recreated consumer was dropped from the new snapshot. This is the "disappears although never deleted" case.
- **Staging during recovery/catchup** (`recoveryUpdates.removeConsumer`): only the first removal per name was kept. A stale delete of the earlier consumer could take that slot, so the later real delete of the recreated consumer was thrown away. This is the "survives although deleted" case.
- **Applying a removal** (`processConsumerRemoval`): when the removal did not match the assignment we hold, it still fell through to a check that compares created times against the consumer on disk. A stale delete carrying a later created time (clock skew between meta leaders) would stop and wipe the running recreated consumer while leaving its assignment in place.

## Fix

- The snapshot builder now only removes a consumer if the removal is for that same consumer.
- Staging ignores a stale removal outright when a recreated consumer is already staged.
- Staging otherwise keeps every removal that is for a different consumer of that name, since which one applies is only known when they are processed.
- The on-disk fallback in `processConsumerRemoval` now only runs when no assignment is registered for that name, which is the startup case it was written for.

One thing you might trip over: the extra removals for the same name are stored in the existing `removeConsumers` map under a longer key (name plus group and created time). I did this to keep the map's type unchanged, but it means the inner map can hold more than one entry per consumer name.

## Tests

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval`: builds a snapshot from a previous snapshot plus log entries, across 17 orderings of create, recreate, stale delete and real delete.
- `TestJetStreamClusterMetaRecoveryStaleConsumerRemoval`: on a real cluster, deletes and recreates a consumer, then replays entries both one by one and staged as in a catchup, checking both give the same result.

Stream removals are also applied by name in these paths; I left that alone as the report is about consumers.
