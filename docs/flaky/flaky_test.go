// Three tests that are wrong in three ways.
// SPDX-License-Identifier: 0BSD
package flaky

import (
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

// A wait for a fixed time: the work takes 8 ms, the test gives it 10.
func TestFixedWait(t *testing.T) {
	var ready atomic.Bool
	go func() {
		time.Sleep(8 * time.Millisecond)
		ready.Store(true)
	}()
	time.Sleep(10 * time.Millisecond)
	if !ready.Load() {
		t.Fatal("not ready after 10 ms")
	}
}

// "The worker has surely started by now."
func TestWorkerHasStarted(t *testing.T) {
	var started atomic.Bool
	go func() { started.Store(true) }()
	for end := time.Now().Add(200 * time.Microsecond); time.Now().Before(end); {
	}
	if !started.Load() {
		t.Fatal("the worker has not started after 200 microseconds")
	}
}

// Two workers add to one number, and nothing keeps them apart.
func TestTwoAdd(t *testing.T) {
	n := 0
	var wg sync.WaitGroup
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 1000; j++ {
				n++
			}
		}()
	}
	wg.Wait()
	if n != 2000 {
		t.Fatalf("n is %d, want 2000", n)
	}
}
