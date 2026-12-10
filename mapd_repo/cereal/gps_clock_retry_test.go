package cereal

import "testing"

// scriptedClock returns its readings in order, one per call.
func scriptedClock(t *testing.T, readings ...uint64) func() uint64 {
	t.Helper()
	return func() uint64 {
		if len(readings) == 0 {
			t.Fatal("clock read more often than scripted")
		}
		value := readings[0]
		readings = readings[1:]
		return value
	}
}

func TestInterruptedClockPairIsReadAgain(t *testing.T) {
	// The first pair spans 3 ms (a preempted read); the second is clean.
	mono := scriptedClock(t, 10_000_000_000, 10_003_000_000, 10_003_100_000, 10_003_100_500)
	boot := scriptedClock(t, 13_001_000_000, 13_003_100_200)
	sample := pairedClockSampleFrom(mono, boot)
	if sample != (clockSample{10_003_100_000, 13_003_100_200, 10_003_100_500}) {
		t.Fatalf("interrupted pair was not re-read: %+v", sample)
	}
	var s GpsSub
	if !s.clockReady(sample) {
		t.Fatal("clean re-read pair was rejected")
	}
}

func TestCleanClockPairIsReadOnce(t *testing.T) {
	mono := scriptedClock(t, 10_000_000_000, 10_000_000_400)
	boot := scriptedClock(t, 13_000_000_200)
	if sample := pairedClockSampleFrom(mono, boot); sample != (clockSample{10_000_000_000, 13_000_000_200, 10_000_000_400}) {
		t.Fatalf("clean pair changed: %+v", sample)
	}
}

func TestPersistentlyInterruptedClockStillFailsClosed(t *testing.T) {
	var monos, boots []uint64
	for i := range uint64(clockPairAttempts) {
		start := 10_000_000_000 + i*10_000_000
		monos = append(monos, start, start+2_000_000)
		boots = append(boots, start+3_000_000_000)
	}
	sample := pairedClockSampleFrom(scriptedClock(t, monos...), scriptedClock(t, boots...))
	if sample.monoAfter-sample.monoBefore != 2_000_000 {
		t.Fatalf("expected the last interrupted pair: %+v", sample)
	}
	var s GpsSub
	if s.clockReady(sample) {
		t.Fatal("an interrupted pair must still be rejected")
	}
}
