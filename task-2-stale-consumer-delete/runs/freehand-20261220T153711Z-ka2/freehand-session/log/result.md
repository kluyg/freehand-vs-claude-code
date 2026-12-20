# done

The fix is in `server/jetstream_cluster.go` and the regression tests are in `server/jetstream_cluster_4_test.go`; nothing is committed. The new tests fail on the old code with both reported symptoms and pass now, as do two targeted subsets of the existing JetStream cluster tests; I did not run the full suite.

**Cause.** There are three ways a consumer delete from the meta log gets applied, and they disagreed on whether a delete is for the consumer currently held:

- **Applying entries one by one** (`processConsumerRemoval`) checks that the delete matches the held consumer, by raft group name or creation time, and ignores it otherwise.
- **Building the async meta snapshot** (`collectStreamAndConsumerChanges`) deleted by name only. A stale delete of the earlier consumer therefore dropped the recreated one from the snapshot.
- **Staging during recovery or catchup** (`recoveryUpdates.removeConsumer`) kept only the first delete seen per consumer name. If that was the stale one, the later real delete of the recreated consumer was lost, so it survived.

Staging also used a slightly different match rule than the live path.

**Fix.**

- One shared rule, `consumerAssignment.isRemovalOf`, is now used by all three paths.
- The snapshot path only drops a consumer if the delete actually matches it.
- Staging ignores a delete that doesn't match the assignment already staged for that name.
- When nothing is staged yet for that name, staging keeps one delete per distinct consumer rather than only the first, and each is checked against the held consumer when applied.

One thing you might trip over: when two different consumers of the same name are both deleted in one staged window, the extra delete is stored in `ru.removeConsumers[streamKey]` under a suffixed key (`<key> 1`). Code that iterates the map is unaffected, but an assertion that the inner map has exactly one entry per consumer name would see two in that case.

**Tests.**

- `TestJetStreamClusterMetaStaleConsumerRemovalIgnored` is table-driven over 18 delete/recreate/stale-delete orderings, including a renamed group and a delete without a creation time. Each ordering is run through the snapshot path and through recovery staging.
- `TestJetStreamClusterMetaCatchupStaleConsumerRemovalIgnored` uses a real 3-node cluster: a server holding the recreated consumer stages a stale delete during catchup and keeps it, then stages a stale delete followed by the real delete and loses it, both in its assignments and in its meta snapshot.
