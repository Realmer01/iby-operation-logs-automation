"""Evaluate segmentation against Dataset A ground truth, three ways.

1. Start-boundary F1 (tolerance-windowed). Cheap and intuitive, but it
   only scores where segments *begin* - a predicted segment that starts
   in the right place and then runs 10x too long still counts as a hit.
   Reported first because it's the headline number, with the caveat.

2. Interval overlap (IoU) against ground-truth executions. This is the
   honest measure of whether recovered "units of work" actually line up
   with real ones, since the deliverable is start+end intervals, not
   just starts. Reports mean best-IoU per ground-truth execution and the
   fraction matched at IoU >= 0.5.

3. Baselines. An F1 or IoU number means nothing without something to
   compare against, so the same metrics are computed for two trivial
   strategies: fixed-interval cuts, and "every app_switch is a boundary".
   If the real segmenter can't beat these, it isn't earning its
   complexity.
"""
import sys, os
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events, gt_executions
from segmenter import build_segments, event_dt, DEFAULT_MIN_SEGMENT_S

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")
TOLERANCE_S = 3.0


def boundary_prf(true_starts, pred_starts, tolerance_s):
    matched_pred = set()
    matched_true = 0
    for t in true_starts:
        for pi, p in enumerate(pred_starts):
            if pi in matched_pred:
                continue
            if abs((t - p).total_seconds()) <= tolerance_s:
                matched_pred.add(pi)
                matched_true += 1
                break
    return matched_true, len(true_starts), len(pred_starts)


def interval_iou(a_start, a_end, b_start, b_end):
    inter = (min(a_end, b_end) - max(a_start, b_start)).total_seconds()
    if inter <= 0:
        return 0.0
    union = (max(a_end, b_end) - min(a_start, b_start)).total_seconds()
    return inter / union if union > 0 else 0.0


def best_ious(execs, pred_intervals):
    """For each gt execution, the IoU of its best-overlapping prediction."""
    out = []
    for ex in execs:
        best = 0.0
        for (ps, pe) in pred_intervals:
            if pe < ex["start_ts"] or ps > ex["end_ts"]:
                continue
            best = max(best, interval_iou(ex["start_ts"], ex["end_ts"], ps, pe))
        out.append(best)
    return out


def fixed_interval_segments(events, period_s):
    """Baseline: cut the session into equal slices, ignoring content."""
    if not events:
        return []
    start, end = event_dt(events[0]), event_dt(events[-1])
    out = []
    t = start
    while t < end:
        nxt = min(t + timedelta(seconds=period_s), end)
        out.append((t, nxt))
        t = nxt
    return out


def app_switch_segments(events, min_segment_s):
    """Baseline: every app_switch starts a new segment."""
    if not events:
        return []
    cuts = [event_dt(events[0])]
    for e in events:
        if e.get("event_type") == "app_switch":
            cuts.append(event_dt(e))
    cuts.append(event_dt(events[-1]))
    cuts = sorted(set(cuts))
    out = []
    for i in range(len(cuts) - 1):
        if (cuts[i + 1] - cuts[i]).total_seconds() >= min_segment_s:
            out.append((cuts[i], cuts[i + 1]))
    return out


def summarize(name, all_true_starts, all_pred_starts, all_ious, tolerance_s):
    matched = sum(m for m, _, _ in all_true_starts)
    n_true = sum(t for _, t, _ in all_true_starts)
    n_pred = sum(p for _, _, p in all_true_starts)
    precision = matched / n_pred if n_pred else 0.0
    recall = matched / n_true if n_true else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    mean_iou = sum(all_ious) / len(all_ious) if all_ious else 0.0
    hit50 = sum(1 for v in all_ious if v >= 0.5) / len(all_ious) if all_ious else 0.0
    print(f"{name:<34} F1={f1:.3f} (P={precision:.3f} R={recall:.3f})  "
          f"meanIoU={mean_iou:.3f}  IoU>=0.5={hit50:.1%}  preds={n_pred}")
    return f1, mean_iou, hit50


def main(min_segment_s=DEFAULT_MIN_SEGMENT_S, tolerance_s=TOLERANCE_S):
    sessions = list_sessions(DATASET_DIR)

    strategies = {
        "segmenter (this project)": lambda ev: [(s["start"], s["end"]) for s in build_segments(ev, min_segment_s=min_segment_s)],
        "baseline: fixed 30s cuts": lambda ev: fixed_interval_segments(ev, 30),
        "baseline: fixed 60s cuts": lambda ev: fixed_interval_segments(ev, 60),
        "baseline: every app_switch": lambda ev: app_switch_segments(ev, min_segment_s),
    }

    acc = {name: {"bnd": [], "iou": []} for name in strategies}

    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        execs = gt_executions(DATASET_DIR, sid)
        if not events or not execs:
            continue
        true_starts = [ex["start_ts"] for ex in execs]

        for name, fn in strategies.items():
            intervals = fn(events)
            pred_starts = [s for s, _ in intervals]
            acc[name]["bnd"].append(boundary_prf(true_starts, pred_starts, tolerance_s))
            acc[name]["iou"].extend(best_ious(execs, intervals))

    print(f"sessions evaluated: {len(sessions)}   "
          f"min_segment_s={min_segment_s}  boundary tolerance={tolerance_s}s")
    print(f"ground-truth executions: {len(acc['segmenter (this project)']['iou'])}\n")
    print("F1 = start-boundary match within tolerance; IoU = interval overlap vs gt executions\n")
    for name in strategies:
        summarize(name, acc[name]["bnd"], None, acc[name]["iou"], tolerance_s)


if __name__ == "__main__":
    main()
