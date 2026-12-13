# done

The fix is in place and both symptoms are gone; the new tests fail without the fix and pass with it. Nothing is committed; the changes are in the working tree.

## Cause

While a server is recovering or catching up, and when the asynchronous meta snapshot is built, consumer removals are staged in `recoveryUpdates` rather than applied one by one. That staging kept one removal per consumer name and never checked which consumer the removal was for:

- **Disappears from the snapshot:** `collectStreamAndConsumerChanges` deleted the consumer by name alone. A stale delete of the earlier consumer therefore removed the recreated one from the snapshot.
- **Survives a later delete:** `removeConsumer` kept only the first removal it saw. If the stale delete came first, the real delete of the recreated consumer was dropped, and the stale one was then ignored when applied.

## Fix (`server/jetstream_cluster.go`)

- **Staging:** a delete that doesn't match a staged recreate is ignored outright. With nothing staged, all distinct deletes are kept, since only when they're applied is it known which one is for the consumer the server holds.
- **Applying:** `processConsumerRemoval` checks each kept delete on its own, as if applied one by one.
- **Snapshot:** a delete only takes a consumer out of the snapshot if it is for that consumer.
- **Delete of a staged consumer:** this now always removes the consumer the server holds, since the staged one had replaced it. Previously the held consumer could survive after "add, then delete" during catchup; this goes slightly beyond the stale-delete case but has the same root.

The `recoveryUpdates` maps keep their shape; the extra bookkeeping sits in two private fields on `consumerAssignment`.

## Regression tests

- `TestJetStreamClusterMetaStaleConsumerRemovalIgnored` (`jetstream_cluster_4_test.go`): named cases for both symptoms, plus an exhaustive check that every sequence of up to three adds and removes ends the same whether applied one by one, staged, or put into a snapshot. I also ran it once at length five and it passed.
- `TestJetStreamClusterRaftCatchupSignalsMetaRecoveryStaleConsumerRemoval` (`jetstream_cluster_1_test.go`): drives the real catchup path on a follower with the stale delete before, after and alongside the real one.

The new and neighbouring tests pass under `-race`, and a broad selection of the existing cluster tests (meta, recovery, catchup, snapshot, recreate, restart) passes; I did not run the full suite.

Not covered by a test: startup recovery where the consumer exists only on disk. It uses the same code, but nothing exercises it directly.
