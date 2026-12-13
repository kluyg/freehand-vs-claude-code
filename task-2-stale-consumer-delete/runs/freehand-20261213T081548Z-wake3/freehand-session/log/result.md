# done

The bug is fixed and covered by two new regression tests; nothing is committed, the changes are in the working tree.

**Cause.** There were two defects around a stale delete, both in `server/jetstream_cluster.go`:

- **Disappears from the meta snapshot.** The async snapshot (`collectStreamAndConsumerChanges`) deleted a consumer by name for any delete in the log, without checking which consumer the delete was issued for. If the recreated consumer was already in the previous snapshot and the stale delete came after it, the recreated consumer was dropped.
- **Survives although deleted.** While recovering or catching up, `recoveryUpdates.removeConsumer` kept only the first delete staged per consumer name. If that first one was the stale delete, the later, real delete of the recreated consumer was thrown away. It also staged the stale delete even after recognising it as stale.

**Fix.**

- The snapshot code now applies the log entries one by one in log order, and a consumer delete only removes the consumer it was issued for. This replaces the stage-then-apply approach in that function.
- `removeConsumer` now ignores a delete entirely when it is stale against the consumer staged under that name. Otherwise it stages one delete per distinct consumer rather than only the first, and `processConsumerRemoval` picks the one that matches when recovery completes.
- The "is this a recreate" check is now one helper, `recreatedAs`, shared by these two places and `applyMetaSnapshot`.

One thing to be aware of: `ru.removeConsumers[streamKey]` can now hold more than one entry for the same consumer name. The first is still under the usual recovery key; further ones are under a longer key.

**Tests** (in `server/jetstream_cluster_4_test.go`):

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval` runs 21 log sequences through the snapshot code.
- `TestJetStreamClusterMetaRecoveryStaleConsumerRemoval` runs 6 sequences through meta catchup on a real cluster.

Without the fix, the first fails on the stale-delete-only cases (consumer vanishes from the snapshot) and the second on the stale-then-deleted cases (consumer survives). With the fix both pass, including under the race detector, and the existing JetStream cluster tests matching snapshot, consumer, meta, recovery and recreate pass too. I did not run the full server test suite.
