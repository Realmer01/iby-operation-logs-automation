import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from segmenter import find_burst_ends, build_segments, detect_boundaries  # noqa: E402

BASE_MS = 1_800_000_000_000  # arbitrary fixed epoch ms, so timestamps are deterministic


def make_event(offset_ms, event_type="mouse_click", app_name="Chrome", url=None):
    e = {
        "timestamp_ms": BASE_MS + offset_ms,
        "event_type": event_type,
        "context": {"active_app": {"app_name": app_name}},
        "payload": {},
    }
    if event_type == "browser_navigation" and url:
        e["payload"]["url"] = url
    return e


class TestBurstDetection(unittest.TestCase):
    def test_rapid_app_switches_form_a_burst(self):
        # 4 app_switch events within 0.1s of each other -> one burst end
        events = [make_event(i * 100, "app_switch") for i in range(4)]
        ends = find_burst_ends(events, burst_gap_s=0.5, min_burst_len=3)
        self.assertEqual(len(ends), 1)

    def test_isolated_app_switches_are_not_a_burst(self):
        # switches 2 seconds apart, well outside burst_gap_s
        events = [make_event(i * 2000, "app_switch") for i in range(4)]
        ends = find_burst_ends(events, burst_gap_s=0.5, min_burst_len=3)
        self.assertEqual(len(ends), 0)

    def test_burst_below_min_length_is_ignored(self):
        events = [make_event(i * 100, "app_switch") for i in range(2)]
        ends = find_burst_ends(events, burst_gap_s=0.5, min_burst_len=3)
        self.assertEqual(len(ends), 0)


class TestBuildSegments(unittest.TestCase):
    def test_short_segments_are_dropped(self):
        # A single 1-second segment (well under the 8s default minimum)
        events = [make_event(0), make_event(1000)]
        segments = build_segments(events, min_segment_s=8.0)
        self.assertEqual(segments, [])

    def test_navigation_events_create_boundaries(self):
        events = (
            [make_event(i * 50, "mouse_click") for i in range(20)]
            + [make_event(20_000, "browser_navigation", url="http://x/#/onboarding")]
            + [make_event(20_000 + i * 50, "mouse_click") for i in range(1, 200)]
        )
        boundaries = detect_boundaries(events)
        nav_time = events[20]["timestamp_ms"]
        self.assertTrue(any(int(b.timestamp() * 1000) == nav_time for b in boundaries))

    def test_empty_events_returns_empty(self):
        self.assertEqual(build_segments([]), [])
        self.assertEqual(detect_boundaries([]), [])


class TestFinalEventIncluded(unittest.TestCase):
    def test_last_event_is_not_dropped(self):
        # One long segment; the final event must land inside it (the
        # half-open slice used to exclude every session's last event).
        events = [make_event(i * 500) for i in range(40)]  # 0 .. 19.5s
        segments = build_segments(events, min_segment_s=1.0)
        self.assertTrue(segments)
        last_ms = events[-1]["timestamp_ms"]
        self.assertEqual(int(segments[-1]["end"].timestamp() * 1000), last_ms)


if __name__ == "__main__":
    unittest.main()
