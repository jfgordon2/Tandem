package main

import (
	"testing"
	"time"

	"pfeifer.dev/mapd/cereal/custom"
	"pfeifer.dev/mapd/maps"
	m "pfeifer.dev/mapd/math"
)

// A matched road, then a tile where a second road also fits the same fix.
func roadThenRival(t *testing.T, rival syntheticWay, bearing float32) (*State, custom.MapdOut, bool) {
	t.Helper()
	local := syntheticWay{1, 8, 35.1, -97.9, 35.2, -97.9, false, 2}
	first := packedRoadTile(t, []syntheticWay{local})
	s := &State{}
	s.Init()
	boot := uint64(10_100_000_000)
	s.bootNow = func() uint64 { return boot }
	s.ProcessGps(ambiguitySample(t, 10_000_000_000, true), true, func(m.Position) (maps.Offline, error) { return first, nil }, time.Unix(0, 0))
	if !s.RoadMatched() {
		t.Fatal("initial road did not match")
	}
	s.Data = packedRoadTile(t, []syntheticWay{local, rival})
	boot += 100_000_000
	sample := ambiguitySample(t, 10_100_000_000, false)
	sample.NewFix = true
	sample.Location.SetBearingDeg(bearing)
	s.ProcessGps(sample, true, nil, time.Unix(0, 100_000_000))
	event, out := decodedOutput(t, s)
	return s, out, event.Valid()
}

func TestCurrentRoadKeptThroughCrossStreet(t *testing.T) {
	crossing := syntheticWay{2, 30, 35.15, -97.95, 35.15, -97.85, false, 6}
	s, out, valid := roadThenRival(t, crossing, 0)
	if !valid || out.RoadStatus() != custom.MapdOut_SampleStatus_matchedLimit || out.WayId() != 1 || out.SpeedLimit() != 8 ||
		s.CurrentWay.SelectionType != custom.WaySelectionType_current {
		t.Fatalf("cross street dropped the current road: valid=%v status=%v way=%d limit=%f", valid, out.RoadStatus(), out.WayId(), out.SpeedLimit())
	}
}

func TestParallelRoadStillAmbiguousWithCurrentRoad(t *testing.T) {
	parallel := syntheticWay{2, 30, 35.1, -97.8999, 35.2, -97.8999, false, 6}
	_, out, valid := roadThenRival(t, parallel, 0)
	if valid || out.RoadStatus() != custom.MapdOut_SampleStatus_unknown || out.SpeedLimit() != 0 {
		t.Fatalf("parallel road did not stay ambiguous: valid=%v status=%v", valid, out.RoadStatus())
	}
}

func TestTurningOntoCrossStreetIsNotHeldOnOldRoad(t *testing.T) {
	// Heading along the cross street: the current road no longer follows the car.
	crossing := syntheticWay{2, 30, 35.15, -97.95, 35.15, -97.85, false, 6}
	_, out, valid := roadThenRival(t, crossing, 90)
	if valid || out.RoadStatus() != custom.MapdOut_SampleStatus_unknown || out.WayId() != 0 {
		t.Fatalf("old road held while turning: valid=%v status=%v way=%d", valid, out.RoadStatus(), out.WayId())
	}
}

func TestDiagonalRoadIsNotTreatedAsCrossing(t *testing.T) {
	// About 27 degrees off the car's heading: beside the road, not across it.
	diagonal := syntheticWay{2, 30, 35.1, -97.925, 35.2, -97.875, false, 6}
	_, out, valid := roadThenRival(t, diagonal, 0)
	if valid || out.RoadStatus() != custom.MapdOut_SampleStatus_unknown {
		t.Fatalf("shallow rival treated as crossing: valid=%v status=%v", valid, out.RoadStatus())
	}
}
