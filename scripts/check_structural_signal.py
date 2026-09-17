"""Throwaway diagnostic: does a structural signal beat idle-gap for boundary detection?

For every gt execution boundary across all Dataset A sessions, look at:
  (1) what event_type is the first event of the new execution
  (2) whether that event is an app_switch, and if so, whether new_app matches
      the app the *session* most commonly starts executions with (a "hub app"
      hypothesis)
  (3) count of window_title_change / clipboard_change events in a short window
      around the boundary, vs a same-length window of "mid-execution" events,
      as a spike check.

This does not build any classifier — just prints aggregate stats to decide
whether to fold a structural rule into the segmenter.
"""
import sys, os
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events, gt_executions
from datetime import datetime, timezone

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")


def event_dt(e):
    return datetime.fromtimestamp(e["timestamp_ms"] / 1000, tz=timezone.utc)


def active_app_name(e):
    ctx = e.get("context", {}) or {}
    app = ctx.get("active_app") or {}
    return app.get("app_name")


def main():
    sessions = list_sessions(DATASET_DIR)

    first_event_type_counts = Counter()
    starting_app_counts = Counter()   # per-session most common starting app match
    hub_app_hit = 0
    hub_app_total = 0

    boundary_wtc_counts = []
    mid_wtc_counts = []
    boundary_clip_counts = []
    mid_clip_counts = []

    WINDOW_S = 2.0

    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        execs = gt_executions(DATASET_DIR, sid)
        if not events or len(execs) < 2:
            continue

        # find first event at/after each execution's start_ts
        # (events sorted; do a simple scan since sessions are modest size)
        starting_apps_this_session = []
        for ex in execs:
            for e in events:
                if event_dt(e) >= ex["start_ts"]:
                    starting_apps_this_session.append(active_app_name(e))
                    break
        if not starting_apps_this_session:
            continue
        hub_app, hub_count = Counter(starting_apps_this_session).most_common(1)[0]

        for i in range(1, len(execs)):
            cur_start = execs[i]["start_ts"]
            first_e = None
            for e in events:
                if event_dt(e) >= cur_start:
                    first_e = e
                    break
            if first_e is None:
                continue
            first_event_type_counts[first_e["event_type"]] += 1

            app_name = active_app_name(first_e)
            hub_app_total += 1
            if app_name == hub_app:
                hub_app_hit += 1

            # window counts
            lo = cur_start.timestamp() - WINDOW_S
            hi = cur_start.timestamp() + WINDOW_S
            wtc = sum(1 for e in events if lo <= event_dt(e).timestamp() <= hi and e["event_type"] == "window_title_change")
            clip = sum(1 for e in events if lo <= event_dt(e).timestamp() <= hi and e["event_type"] == "clipboard_change")
            boundary_wtc_counts.append(wtc)
            boundary_clip_counts.append(clip)

            # mid-execution comparison point: midpoint of current execution
            mid_ts = (execs[i]["start_ts"].timestamp() + execs[i]["end_ts"].timestamp()) / 2
            lo2, hi2 = mid_ts - WINDOW_S, mid_ts + WINDOW_S
            wtc2 = sum(1 for e in events if lo2 <= event_dt(e).timestamp() <= hi2 and e["event_type"] == "window_title_change")
            clip2 = sum(1 for e in events if lo2 <= event_dt(e).timestamp() <= hi2 and e["event_type"] == "clipboard_change")
            mid_wtc_counts.append(wtc2)
            mid_clip_counts.append(clip2)

    print("First event type at execution start (all boundaries):")
    total = sum(first_event_type_counts.values())
    for et, c in first_event_type_counts.most_common():
        print(f"  {et}: {c} ({100*c/total:.1f}%)")

    print(f"\n'Hub app' hypothesis: first event's active app == session's most common starting app")
    print(f"  hit rate: {hub_app_hit}/{hub_app_total} = {100*hub_app_hit/hub_app_total:.1f}%")

    def avg(a):
        return sum(a) / len(a) if a else 0.0

    print(f"\nwindow_title_change count in +-{WINDOW_S}s window:")
    print(f"  at boundary: avg={avg(boundary_wtc_counts):.3f}  mid-execution: avg={avg(mid_wtc_counts):.3f}")
    print(f"clipboard_change count in +-{WINDOW_S}s window:")
    print(f"  at boundary: avg={avg(boundary_clip_counts):.3f}  mid-execution: avg={avg(mid_clip_counts):.3f}")


if __name__ == "__main__":
    main()
