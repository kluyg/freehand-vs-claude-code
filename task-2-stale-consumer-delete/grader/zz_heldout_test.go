// Held-out regression test for the A/B trial. Derived from the test added upstream in
// nats-io/nats-server commit 09192f93d81d93d75819d96f523cb6d0efadc894 (Apache License 2.0),
// renamed so it cannot collide with a test the agent writes. Never show this file to the agent.
// Two changes from upstream, neither of which alters what is asserted: waits are 10s instead of 2s,
// and the two snapshot calls retry while the server's own snapshot is still in progress. Without
// them the test fails on slow disks with "raft: snapshot is already in progress".

//go:build !skip_js_tests

package server

import (
	"errors"
	"testing"
	"time"

	"github.com/nats-io/nats.go/jetstream"
)

func TestHeldOutMetaStaleConsumerRemoval(t *testing.T) {
	ccfg := jetstream.ConsumerConfig{Name: "consumer", Replicas: 1}
	assignment := func(mjs *jetStream, name string) *consumerAssignment {
		mjs.mu.RLock()
		defer mjs.mu.RUnlock()
		if ca := mjs.consumerAssignment(globalAccountName, "TEST", name); ca != nil {
			return ca.clone()
		}
		return nil
	}
	newRecoveryUpdates := func() *recoveryUpdates {
		return &recoveryUpdates{
			removeStreams:   make(map[string]*streamAssignment),
			removeConsumers: make(map[string]map[string]*consumerAssignment),
			addStreams:      make(map[string]*streamAssignment),
			updateStreams:   make(map[string]*streamAssignment),
			updateConsumers: make(map[string]map[string]*consumerAssignment),
		}
	}
	// Processes the staged updates, in the order recovery completes.
	process := func(mjs *jetStream, ru *recoveryUpdates) {
		for _, cas := range ru.removeConsumers {
			for _, ca := range cas {
				mjs.processConsumerRemoval(ca)
			}
		}
		for _, sa := range ru.removeStreams {
			mjs.processStreamRemoval(sa)
		}
		for _, sa := range ru.addStreams {
			mjs.processStreamAssignment(sa)
		}
		for _, sa := range ru.updateStreams {
			mjs.processUpdateStreamAssignment(sa)
		}
		for _, cas := range ru.updateConsumers {
			for _, ca := range cas {
				mjs.processConsumerAssignment(ca)
			}
		}
		mjs.clearMetaRecovering()
	}

	// A stale removal of a consumer should always be skipped.
	for _, mode := range []string{"recovery", "catchup", "catchup-snapshot", "async-snapshot"} {
		for _, recreate := range []string{"kept", "deleted", "deleted-before-stale"} {
			deleted := recreate != "kept"
			// The stale removal comes after the recreated consumer is already removed.
			staleLast := recreate == "deleted-before-stale"
			// Orders the stale removal relative to the entry removing the recreated consumer, if any.
			inOrder := func(stale, remove *Entry) []*Entry {
				if remove == nil {
					return []*Entry{stale}
				} else if staleLast {
					return []*Entry{remove, stale}
				}
				return []*Entry{stale, remove}
			}
			t.Run(mode+"/recreate-"+recreate, func(t *testing.T) {
				c := createJetStreamClusterExplicit(t, "R3S", 3)
				defer c.shutdown()

				nc, js := jsClientConnectNewAPI(t, c.randomServer())
				defer nc.Close()
				ctx := t.Context()

				_, err := js.CreateStream(ctx, jetstream.StreamConfig{Name: "TEST", Replicas: 1})
				require_NoError(t, err)
				_, err = js.CreateConsumer(ctx, "TEST", ccfg)
				require_NoError(t, err)

				mjs := c.leader().getJetStream()
				// The consumer's server can reply before the meta leader applied the assignment.
				var oca *consumerAssignment
				checkFor(t, 10*time.Second, 50*time.Millisecond, func() error {
					if oca = assignment(mjs, "consumer"); oca == nil {
						return errors.New("consumer not applied yet")
					}
					return nil
				})

				// Get the snapshot before recreating the consumer, so we can recover through the recreate.
				snap, _, _, err := mjs.metaSnapshot()
				require_NoError(t, err)

				require_NoError(t, js.DeleteConsumer(ctx, "TEST", "consumer"))
				_, err = js.CreateConsumer(ctx, "TEST", ccfg)
				require_NoError(t, err)
				var nca *consumerAssignment
				checkFor(t, 10*time.Second, 50*time.Millisecond, func() error {
					if nca = assignment(mjs, "consumer"); nca == nil || nca.Group.Name == oca.Group.Name {
						return errors.New("recreated consumer not applied yet")
					}
					return nil
				})

				stale := newEntry(EntryNormal, encodeDeleteConsumerAssignment(oca))
				var ca *consumerAssignment
				switch mode {
				case "recovery":
					// Remove the stream so we can recover fresh, from the snapshot with the earlier consumer.
					require_NoError(t, js.DeleteStream(ctx, "TEST"))
					checkFor(t, 10*time.Second, 50*time.Millisecond, func() error {
						mjs.mu.RLock()
						defer mjs.mu.RUnlock()
						if mjs.streamAssignment(globalAccountName, "TEST") != nil {
							return errors.New("stream not removed yet")
						}
						return nil
					})
					var remove *Entry
					if deleted {
						remove = newEntry(EntryNormal, encodeDeleteConsumerAssignment(nca))
					}
					entries := append([]*Entry{
						newEntry(EntrySnapshot, snap),
						newEntry(EntryNormal, encodeDeleteConsumerAssignment(oca)),
						newEntry(EntryNormal, encodeAddConsumerAssignment(nca)),
					}, inOrder(stale, remove)...)
					mjs.setMetaRecovering()
					ru := newRecoveryUpdates()
					_, _, err = mjs.applyMetaEntries(entries, ru)
					require_NoError(t, err)
					process(mjs, ru)
					ca = assignment(mjs, "consumer")

				case "catchup", "catchup-snapshot":
					// Catch up while holding the recreated consumer.
					var remove *Entry
					if mode == "catchup" && deleted {
						remove = newEntry(EntryNormal, encodeDeleteConsumerAssignment(nca))
					} else if mode == "catchup-snapshot" {
						snap, _, _, err := mjs.metaSnapshot()
						require_NoError(t, err)
						if deleted {
							streams, err := mjs.decodeMetaSnapshot(snap)
							require_NoError(t, err)
							delete(streams[globalAccountName]["TEST"].consumers, "consumer")
							snap, _, _, err = mjs.encodeMetaSnapshot(streams)
							require_NoError(t, err)
						}
						remove = newEntry(EntrySnapshot, snap)
					}
					ru := newRecoveryUpdates()
					_, _, err = mjs.applyMetaEntries(inOrder(stale, remove), ru)
					require_NoError(t, err)
					process(mjs, ru)
					ca = assignment(mjs, "consumer")

				case "async-snapshot":
					// The last snapshot already contains the recreated consumer, the log after it the stale delete.
					meta := mjs.getMetaGroup()
					snap, _, _, err := mjs.metaSnapshot()
					require_NoError(t, err)
					// The server's own snapshot after recovery can still be running on a slow disk.
					checkFor(t, 10*time.Second, 50*time.Millisecond, func() error {
						return meta.InstallSnapshot(snap, false)
					})
					if staleLast {
						require_NoError(t, js.DeleteConsumer(ctx, "TEST", "consumer"))
						// Wait for the removal to be applied, so the stale removal follows it in the log.
						checkFor(t, 10*time.Second, 50*time.Millisecond, func() error {
							if assignment(mjs, "consumer") != nil {
								return errors.New("consumer not removed yet")
							}
							return nil
						})
						require_NoError(t, meta.ForwardProposal(stale.Data))
					} else {
						require_NoError(t, meta.ForwardProposal(stale.Data))
						if deleted {
							require_NoError(t, js.DeleteConsumer(ctx, "TEST", "consumer"))
						}
					}
					// Wait for all of the above to be applied.
					_, err = js.CreateConsumer(ctx, "TEST", jetstream.ConsumerConfig{Name: "other", Replicas: 1})
					require_NoError(t, err)
					checkFor(t, 10*time.Second, 50*time.Millisecond, func() error {
						if assignment(mjs, "other") == nil {
							return errors.New("consumer not applied yet")
						}
						return nil
					})

					// Generate the snapshot like the async snapshot does, from the last snapshot and the log after it.
					var cp RaftNodeCheckpoint
					checkFor(t, 10*time.Second, 50*time.Millisecond, func() (err error) {
						cp, err = meta.CreateSnapshotCheckpoint(false)
						return err
					})
					defer cp.Abort()
					data, err := cp.LoadLastSnapshot()
					require_NoError(t, err)
					streams, err := mjs.decodeMetaSnapshot(data)
					require_NoError(t, err)
					require_NoError(t, mjs.collectStreamAndConsumerChanges(cp, streams))
					ca = streams[globalAccountName]["TEST"].consumers["consumer"]
				}

				if deleted {
					require_True(t, ca == nil)
				} else {
					require_NotNil(t, ca)
					require_Equal(t, ca.Group.Name, nca.Group.Name)
				}
			})
		}
	}
}
