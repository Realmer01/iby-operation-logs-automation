"""Boundary detection: split a session's event stream into candidate work segments.

Primary signal: rapid app_switch bursts. Windows-style alt-tab/window-cycling
produces many app_switch events in quick succession when a person is looking
for the right window to resume or start a task; the moment such a burst ends
(they settle into an app and start real work) reliably marks a segment start.

This beat two alternatives tried on Dataset A's 1,752 ground-truth boundaries:
  - idle-time gap alone:                    unusable (heavy distribution overlap,
                                             see scripts/calibrate_gaps.py)
  - "return to session hub app" alone:      F1 0.055 (scripts/check_structural_signal.py -
                                             the per-execution hit-rate check that motivated
                                             it was correct, but hub-app runs often span
                                             several consecutive executions of the same
                                             process with no detectable sub-boundary)
  - app_switch burst (this file):           F1 0.521 (precision 0.46, recall 0.60),
                                             tuned via scripts/check_burst_signal.py
  - burst UNION hub-app-entry:              F1 0.510 - no better than burst alone,
                                             so hub-app-entry was dropped rather than kept
                                             as a second signal, to avoid adding complexity
                                             (and false positives) for no accuracy gain.

Fallback: for the rare session with no qualifying app_switch burst at all,
fall back to a plain idle-gap threshold so no session is left unsegmented.
"""
from datetime import datetime, timezone

BURST_GAP_S = 0.5
MIN_BURST_LEN = 3
MERGE_EPS_S = 5.0
GAP_FALLBACK_THRESHOLD_S = 1.0
DEFAULT_MIN_SEGMENT_S = 3.0


def event_dt(e):
    return datetime.fromtimestamp(e["timestamp_ms"] / 1000, tz=timezone.utc)


def active_app_name(e):
    """Best-effort active app name for an event (used by the labeler, not boundaries)."""
    ctx = e.get("context", {}) or {}
    app = ctx.get("active_app") or {}
    name = app.get("app_name")
    if name:
        return name
    if e.get("event_type") == "app_switch":
        return (e.get("payload", {}) or {}).get("new_app", {}).get("app_name")
    return None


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


def detect_boundaries(events, burst_gap_s=BURST_GAP_S, min_burst_len=MIN_BURST_LEN,
                       merge_eps_s=MERGE_EPS_S, gap_fallback_s=GAP_FALLBACK_THRESHOLD_S):
    """Return sorted list of boundary datetimes (each = start of a new segment)."""
    if not events:
        return []

    burst_ends = find_burst_ends(events, burst_gap_s, min_burst_len)

    if not burst_ends:
        # Fallback: no qualifying burst anywhere in this session - use idle gaps.
        boundaries = {event_dt(events[0])}
        for i in range(1, len(events)):
            gap = (event_dt(events[i]) - event_dt(events[i - 1])).total_seconds()
            if gap >= gap_fallback_s:
                boundaries.add(event_dt(events[i]))
        return sorted(boundaries)

    boundaries = set(burst_ends)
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
    boundaries.append(event_dt(events[-1]))  # sentinel end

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
