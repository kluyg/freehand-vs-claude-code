// Held-out regression test for the A/B trial. Derived from the test added upstream in
// nats-io/nats-server commit 2f74b65a24a740756a2fe53f1b059df1d9ebb437 (Apache License 2.0),
// renamed so it cannot collide with a test the agent writes. Never show this file to the agent.

//go:build !skip_js_tests

package server

import (
	"fmt"
	"testing"
	"time"

	"github.com/nats-io/nats.go"
)

func TestHeldOutRemoteUsageNoMetaLockWait(t *testing.T) {
	c := createJetStreamClusterExplicit(t, "R3S", 3)
	defer c.shutdown()

	nc, js := jsClientConnect(t, c.randomServer())
	defer nc.Close()

	_, err := js.AddStream(&nats.StreamConfig{Name: "TEST", Subjects: []string{"foo"}, Replicas: 3, Storage: nats.MemoryStorage})
	require_NoError(t, err)
	sl := c.streamLeader(globalAccountName, "TEST")

	// Wait for the remote usage entries to exist, so updates are steady-state.
	_, err = js.Publish("foo", nil)
	require_NoError(t, err)
	jsa := sl.getJetStream().lookupAccount(sl.globalAccount())
	require_NotNil(t, jsa)
	checkFor(t, 5*time.Second, 100*time.Millisecond, func() error {
		jsa.usageMu.RLock()
		defer jsa.usageMu.RUnlock()
		if n := len(jsa.rusage); n != len(c.servers)-1 {
			return fmt.Errorf("expected %d remote usage entries, got %d", len(c.servers)-1, n)
		}
		return nil
	})

	// Hold the JetStream lock on the stream leader, usage updates read on the routes must not wait on it.
	const ackWait = 2 * time.Second
	sjs := sl.getJetStream()
	sjs.mu.Lock()
	released := make(chan struct{})
	go func() {
		defer close(released)
		time.Sleep(usageTick + ackWait + time.Second)
		sjs.mu.Unlock()
	}()
	defer func() { <-released }()

	// After a usage update came in over the routes, Raft traffic on them must still be read.
	time.Sleep(usageTick + 500*time.Millisecond)
	_, err = js.Publish("foo", nil, nats.AckWait(ackWait))
	require_NoError(t, err)
}
