"""Size the automation opportunity honestly, in two directions.

Two questions the report needs real numbers for, not adjectives:

1. How big is the slice Step 3 actually targets? Measured as the time
   between first touching the #pi-note field and clicking #btn-pi-ok,
   summed over the payroll_items process - i.e. exactly the work the
   note-generation engine would remove.

2. How big is the slice we deliberately did NOT target? Measured as time
   attributed per application across all segments. Word document work is
   the relevant comparison, since 73-92% of processes #2-5 open Word.

The point of running both is that the first number turns out to be much
smaller than the second, and the report says so rather than hedging.
Idle bridges over 30s are excluded from the per-app attribution so that
one long unattended pause can't inflate whichever app happened to be in
the foreground.
"""
import sys, os
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events
from segmenter import build_segments, event_dt
from labeler import cluster_segments, name_clusters

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_b")
TARGET_LABEL = "payroll_items"
NOTE_FIELD_ID = "pi-note"
CONFIRM_BUTTON_ID = "btn-pi-ok"
MAX_BRIDGE_S = 30.0


def element_id(event):
    payload = event.get("payload", {}) or {}
    el = payload.get("element") or payload.get("field") or {}
    return el.get("id") or (el.get("attributes") or {}).get("id")


def main():
    segments, labels = [], []
    for sid in list_sessions(DATASET_DIR):
        events = load_session_events(DATASET_DIR, sid)
        if events:
            segments.extend(build_segments(events))
    labels = name_clusters(segments, cluster_segments(segments))

    # --- 1. the slice Step 3 targets -------------------------------------
    target = [s for s, n in zip(segments, labels) if n == TARGET_LABEL]
    target_total = sum((s["end"] - s["start"]).total_seconds() for s in target)
    note_total, episodes = 0.0, 0
    for seg in target:
        started = None
        for e in seg["events"]:
            eid = element_id(e)
            if eid == NOTE_FIELD_ID and started is None:
                started = event_dt(e)
            elif eid == CONFIRM_BUTTON_ID and started is not None:
                note_total += (event_dt(e) - started).total_seconds()
                episodes += 1
                started = None

    # --- 2. where time actually goes, by application ---------------------
    app_time = Counter()
    for seg in segments:
        evs = seg["events"]
        for i in range(1, len(evs)):
            delta = (event_dt(evs[i]) - event_dt(evs[i - 1])).total_seconds()
            if delta > MAX_BRIDGE_S:
                continue
            ctx = evs[i - 1].get("context") or {}
            app = (ctx.get("active_app") or {}).get("app_name") or "unknown"
            app_time[app] += delta
    attributed = sum(app_time.values())

    print(f"segments: {len(segments)}    attributed time: {attributed / 60:.1f} min\n")

    print(f"[1] Slice targeted by the Step 3 prototype ({TARGET_LABEL})")
    print(f"    confirmations observed:        {episodes}")
    print(f"    time in note-entry + submit:   {note_total / 60:.1f} min")
    print(f"    share of this process:         {100 * note_total / target_total:.1f}%")
    print(f"    share of ALL attributed time:  {100 * note_total / attributed:.1f}%")
    if episodes:
        print(f"    average per confirmation:      {note_total / episodes:.1f}s "
              f"(test-environment timing - the README notes waits are compressed)")

    print(f"\n[2] Where time actually goes, by application")
    for app, secs in app_time.most_common(8):
        print(f"    {app:<26} {secs / 60:>6.1f} min  ({100 * secs / attributed:>4.1f}%)")

    word = app_time.get("Microsoft Word", 0.0)
    if word and note_total:
        print(f"\n    Word document work is {word / note_total:.1f}x larger than the "
              f"slice the prototype targets.")
        print("    That gap is the deliberate tradeoff discussed in the final report:")
        print("    the smaller slice is fully specified by the logs; the larger one is not.")


if __name__ == "__main__":
    main()
