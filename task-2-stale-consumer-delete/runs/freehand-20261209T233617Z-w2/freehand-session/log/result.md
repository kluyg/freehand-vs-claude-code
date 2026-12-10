# done

The stale delete is now ignored in both places it was mishandled, and two regression tests cover it. The changes are uncommitted in `server/jetstream_cluster.go` and `server/jetstream_cluster_4_test.go`.

## Cause

Both symptoms come from the `recoveryUpdates` staging structure, which collects removals and updates without knowing which consumer is actually held.

- **Consumer disappears from the meta snapshot:** `collectStreamAndConsumerChanges` staged the log entries and then deleted every staged removal by consumer name alone. A stale delete of the earlier consumer therefore removed the recreated one whenever the recreate was already in the previous snapshot.
- **Consumer survives although deleted afterwards:** `recoveryUpdates.removeConsumer` kept only the first staged removal per name. With a stale delete followed by the real delete, the stale one was kept, `processConsumerRemoval` ignored it as not matching, and the real delete was lost.

## Fix

- **Snapshot path:** `collectStreamAndConsumerChanges` now applies the entries one by one onto the last snapshot's assignments, as the meta layer does live. A removal only takes effect if it targets the consumer held at that point.
- **Recovery path:** `removeConsumer` now stages one removal per distinct consumer (raft group plus creation time) instead of only the first. The field type is unchanged; extra removals sit under an additional key in the same inner map, so existing loops over `ru.removeConsumers` process them.
- **One shared rule:** a new `isRemovalOf` helper holds the match rule (same raft group, or same non-zero creation time). `processConsumerRemoval`, the recovery staging and the snapshot path all use it.

## Tests

- `TestJetStreamClusterMetaSnapshotStaleConsumerRemoval`: table of delete/recreate/stale-delete sequences run through an encoded snapshot round trip, including group renames and assignments without a creation time.
- `TestJetStreamClusterMetaRecoveryStaleConsumerRemoval`: replays the entries through recovery on a real cluster, with and without a later real delete.

Against the original code these fail in exactly the two ways you described; with the fix they pass. I also compared the snapshot result against step-by-step application on 200,000 random logs with a throwaway test (not kept), and it matched every time. Three background sweeps of related JetStream cluster and Raft checkpoint tests passed (about 400 tests); I did not run the full suite.

## Things I left alone

- **Stream update after stream delete:** the snapshot path still treats a stream update entry as an add, as before. A stale stream update arriving after a stream delete would put the stream back in the snapshot, whereas live processing ignores it. It is a separate bug of the same family; say if you want it fixed too.
- **Rename without a creation time, during recovery:** a deleted consumer can still survive recovery staging if it has no creation time, its single-node group was renamed in the replayed log, and the server already holds its assignment. This was already the case and should not arise at a real startup, where no assignments are held yet.
