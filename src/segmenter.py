"""Boundary detection: split a session's event stream into candidate work segments.

Primary signal: rapid app_switch bursts. Windows-style alt-tab/window-cycling
produces many app_switch events in quick succession when a person is looking
for the right window to resume or start a task; the moment such a burst ends
(they settle into an app and start real work) reliably marks a segment start.

Approaches tried on Dataset A's 1,752 ground-truth boundaries, in order:
  - idle-time gap alone:                    unusable (heavy distribution overlap,
                                             see scripts/calibrate_gaps.py)
  - "return to session hub app" alone:      F1 0.055 (scripts/check_structural_signal.py -
                                             the per-execution hit-rate check that motivated
                                             it was correct, but hub-app runs often span
                                             several consecutive executions of the same
                                             process with no detectable sub-boundary)
  - app_switch burst alone:                 F1 0.521 (precision 0.46, recall 0.60),
                                             tuned via scripts/check_burst_signal.py
  - burst UNION hub-app-entry:              F1 0.510 - no better than burst alone,
                                             so hub-app-entry was dropped rather than kept
                                             as a second signal, to avoid adding complexity
                                             (and false positives) for no accuracy gain.
  - THIS FILE as it now stands, i.e. burst
    + browser_navigation + adaptive gap
    fallback + 8s minimum segment:          F1 0.710 (precision 0.63, recall 0.81),
                                             mean IoU 0.754, 85.9% of ground-truth
                                             executions matched at IoU >= 0.5.
                                             Best trivial baseline (fixed 30s cuts)
                                             manages F1 0.146 / mean IoU 0.558.
                                             See scripts/evaluate_segmenter.py - note
                                             F1 alone only scores segment *starts*,
                                             which is why IoU is reported with it.

Fallback: Dataset B sessions mostly don't alt-tab between apps at all (work
happens inside one browser window - see WORKLOG.md), so the burst signal,
tuned on Dataset A, often finds nothing there. A fixed idle-gap threshold
carried over from Dataset A also failed outright on B (its event rhythm is
much choppier - a 1.0s threshold produced 213 boundaries, almost all
sub-3-second fragments, for one 690s session). Instead the gap fallback is
now *session-adaptive*: threshold = the session's own high percentile of
inter-event gaps, so it scales to each session's rhythm instead of assuming
Dataset A's. browser_navigation events are also always treated as boundary
candidates - a page change is a content-agnostic proxy for "moved to a new
piece of work" that doesn't depend on how many apps a workflow touches.
"""
from datetime import datetime, timedelta, timezone

BURST_GAP_S = 0.5
MIN_BURST_LEN = 3
MERGE_EPS_S = 5.0
GAP_FALLBACK_PERCENTILE = 90
GAP_FALLBACK_FLOOR_S = 0.5
DEFAULT_MIN_SEGMENT_S = 8.0


def event_dt(e):
    return datetime.fromtimestamp(e["timestamp_ms"] / 1000, tz=timezone.utc)


def find_burst_ends(events, burst_gap_s=BURST_GAP_S, min_burst_len=MIN_BURST_LEN):
    """Timestamp of the last event in each qualifying rapid app_switch burst."""
    ends = []
    i = 0
    n = len(events)
    while i < n:
        if events[i]["event_type"] != "app_switch":
            i += 1
            continue
        j = i
        while j + 1 < n and events[j + 1]["event_type"] == "app_switch" and \
                (event_dt(events[j + 1]) - event_dt(events[j])).total_seconds() <= burst_gap_s:
            j += 1
        if (j - i + 1) >= min_burst_len:
            ends.append(event_dt(events[j]))
        i = j + 1
    return ends


def merge_close(times, eps_s=MERGE_EPS_S):
    if not times:
        return []
    times = sorted(times)
    merged = [times[0]]
    for t in times[1:]:
        if (t - merged[-1]).total_seconds() < eps_s:
            continue
        merged.append(t)
    return merged


def _adaptive_gap_threshold(events, percentile=GAP_FALLBACK_PERCENTILE, floor_s=GAP_FALLBACK_FLOOR_S):
    gaps = sorted(
        (event_dt(events[i]) - event_dt(events[i - 1])).total_seconds()
        for i in range(1, len(events))
    )
    if not gaps:
        return floor_s
    idx = min(len(gaps) - 1, int(percentile / 100 * len(gaps)))
    return max(floor_s, gaps[idx])


def _navigation_times(events):
    return [event_dt(e) for e in events if e.get("event_type") == "browser_navigation"]


def detect_boundaries(events, burst_gap_s=BURST_GAP_S, min_burst_len=MIN_BURST_LEN,
                       merge_eps_s=MERGE_EPS_S, gap_percentile=GAP_FALLBACK_PERCENTILE,
                       gap_floor_s=GAP_FALLBACK_FLOOR_S):
    """Return sorted list of boundary datetimes (each = start of a new segment)."""
    if not events:
        return []

    burst_ends = find_burst_ends(events, burst_gap_s, min_burst_len)
    nav_times = _navigation_times(events)

    boundaries = set(burst_ends)
    boundaries.update(nav_times)

    if not burst_ends:
        # No app-switch-burst signal in this session (e.g. single-app,
        # browser-based work) - fall back to this session's own gap rhythm
        # rather than a threshold tuned on a different dataset.
        threshold = _adaptive_gap_threshold(events, gap_percentile, gap_floor_s)
        for i in range(1, len(events)):
            gap = (event_dt(events[i]) - event_dt(events[i - 1])).total_seconds()
            if gap >= threshold:
                boundaries.add(event_dt(events[i]))

    boundaries.add(event_dt(events[0]))
    return merge_close(sorted(boundaries), merge_eps_s)


def build_segments(events, min_segment_s=DEFAULT_MIN_SEGMENT_S, **boundary_kwargs):
    """Return list of {start, end, events} segments.

    Segments shorter than min_segment_s are dropped (treated as noise /
    incidental clicks rather than a recoverable unit of work) - the README
    notes operations unrelated to any business process are mixed into the
    stream, and forcing those into an adjacent segment's label would be
    worse than omitting them.
    """
    if not events:
        return []

    boundaries = detect_boundaries(events, **boundary_kwargs)
    # Sentinel is one tick past the last event so that the final event falls
    # inside the last segment - the slice below is half-open (< seg_end), so
    # using the last event's own timestamp would drop it from every segment.
    last_t = event_dt(events[-1])
    boundaries.append(last_t + timedelta(milliseconds=1))

    segments = []
    ptr = 0
    for b_idx in range(len(boundaries) - 1):
        seg_start = boundaries[b_idx]
        seg_end = boundaries[b_idx + 1]
        seg_events = []
        while ptr < len(events) and event_dt(events[ptr]) < seg_end:
            if event_dt(events[ptr]) >= seg_start:
                seg_events.append(events[ptr])
            ptr += 1
        if not seg_events:
            continue
        duration = (event_dt(seg_events[-1]) - event_dt(seg_events[0])).total_seconds()
        if duration < min_segment_s:
            continue
        segments.append({
            "start": event_dt(seg_events[0]),
            "end": event_dt(seg_events[-1]),
            "events": seg_events,
        })

    return segments
