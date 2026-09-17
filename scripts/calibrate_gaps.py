"""Check whether inter-event idle gaps separate cleanly at ground-truth process boundaries.

For each session in dataset_a, load events + gt executions, and bucket every
inter-event gap as either "at a gt boundary" (falls between end of one execution
and start of next) or "within an execution". Compare distributions.
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from loader import list_sessions, load_session_events, gt_executions
from datetime import datetime, timezone

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")


def event_dt(e):
    return datetime.fromtimestamp(e["timestamp_ms"] / 1000, tz=timezone.utc)


def main():
    sessions = list_sessions(DATASET_DIR)
    boundary_gaps = []
    within_gaps = []
    n_sessions_used = 0

    for sid in sessions:
        try:
            events = load_session_events(DATASET_DIR, sid)
            execs = gt_executions(DATASET_DIR, sid)
        except FileNotFoundError:
            continue
        if not events or not execs:
            continue
        n_sessions_used += 1

        # Build interval list sorted by start
        intervals = [(ex["start_ts"], ex["end_ts"]) for ex in execs]

        for i in range(1, len(events)):
            prev_t = event_dt(events[i - 1])
            cur_t = event_dt(events[i])
            gap = (cur_t - prev_t).total_seconds()
            if gap <= 0:
                continue

            # is there a gt execution boundary strictly between prev_t and cur_t?
            is_boundary = any(prev_t <= s <= cur_t or prev_t <= e <= cur_t for s, e in intervals)
            # is this pair fully inside a single execution (not spanning any boundary)?
            inside_one = any(s <= prev_t and cur_t <= e for s, e in intervals)

            if is_boundary:
                boundary_gaps.append(gap)
            elif inside_one:
                within_gaps.append(gap)

    def stats(name, arr):
        if not arr:
            print(f"{name}: no data")
            return
        arr_sorted = sorted(arr)
        n = len(arr_sorted)
        def pct(p):
            idx = min(n - 1, int(p * n))
            return arr_sorted[idx]
        print(f"{name}: n={n} min={arr_sorted[0]:.2f} p25={pct(0.25):.2f} "
              f"median={pct(0.5):.2f} p75={pct(0.75):.2f} p90={pct(0.9):.2f} "
              f"p95={pct(0.95):.2f} max={arr_sorted[-1]:.2f}")

    print(f"sessions used: {n_sessions_used}/{len(sessions)}")
    stats("within-execution gaps (sec)", within_gaps)
    stats("boundary-spanning gaps (sec)", boundary_gaps)


if __name__ == "__main__":
    main()
