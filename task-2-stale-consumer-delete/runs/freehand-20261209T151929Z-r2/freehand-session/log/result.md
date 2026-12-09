# done

The bug is fixed and covered by two regression tests; the changes are uncommitted in `server/jetstream_cluster.go` and `server/jetstream_cluster_4_test.go`.

## Cause

Staged meta changes (`recoveryUpdates`) kept only one removal per consumer name, and that was the first one seen. Two things went wrong from there:

- **Disappears though never deleted:** the async meta snapshot builder (`collectStreamAndConsumerChanges`) deleted the consumer by name for any staged removal. It never checked that the removal was for the consumer the snapshot actually held, so a stale delete of the earlier consumer wiped the recreated one.
- **Survives though deleted afterwards:** when a stale delete arrived first, it took the single slot and the real delete of the recreated consumer was dropped. At the end of recovery or catchup only the stale one was applied, it didn't match, and the consumer stayed.

## Fix

- Every distinct removal per consumer name is now staged, in order, and all of them are applied at the end of recovery or catchup and when building a snapshot. Each one only takes effect if it matches the consumer actually held.
- The snapshot builder now only removes a consumer when the removal is for that same consumer (same creation time or same raft group).
- A removal that is stale relative to an already-staged recreate is dropped entirely rather than staged.

`removeConsumers` keeps its shape, one entry per name, so existing code and tests that read it still work.

## Tests

- `TestJetStreamClusterMetaStaleConsumerRemovalAfterRecreate`: 23 orderings of create, delete, recreate and stale delete replayed on top of a snapshot, checking which consumer is left.
- `TestJetStreamClusterRaftCatchupSignalsMetaRecoveryStaleConsumerRemoval`: a real 3-node cluster where a follower in catchup gets a stale delete (consumer must stay), then a stale delete followed by the real one (consumer must go).

Both fail on the original code and pass with the fix, including under `-race`. A run of 122 related cluster tests (meta, recovery, recreate, catchup, orphans) also passes; I did not run the full suite.

One behaviour to be aware of: a consumer deleted and recreated many times within one recovery window now stages one removal per incarnation instead of one in total.
