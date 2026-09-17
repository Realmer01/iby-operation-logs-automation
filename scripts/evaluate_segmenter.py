"""Evaluate the segmenter's boundary detection against Dataset A ground truth.

Boundary-level precision/recall/F1 with a tolerance window (segment starts
are compressed/synthetic timing, so exact-timestamp matching isn't the
right bar - see README's note on shortened wait times).
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events, gt_executions
from segmenter import build_segments, DEFAULT_MIN_SEGMENT_S

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")
TOLERANCE_S = 3.0


def evaluate(min_segment_s=DEFAULT_MIN_SEGMENT_S,
             tolerance_s=TOLERANCE_S, max_sessions=None, verbose=False):
    sessions = list_sessions(DATASET_DIR)
    if max_sessions:
        sessions = sessions[:max_sessions]

    total_true_boundaries = 0
    total_pred_boundaries = 0
    total_matched = 0
    total_true_segs = 0
    total_pred_segs = 0

    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        execs = gt_executions(DATASET_DIR, sid)
        if not events or not execs:
            continue

        true_starts = [ex["start_ts"] for ex in execs]
        segments = build_segments(events, min_segment_s=min_segment_s)
        pred_starts = [seg["start"] for seg in segments]

        total_true_segs += len(true_starts)
        total_pred_segs += len(pred_starts)
        total_true_boundaries += len(true_starts)
        total_pred_boundaries += len(pred_starts)

        matched_true = set()
        matched_pred = set()
        for ti, t in enumerate(true_starts):
            for pi, p in enumerate(pred_starts):
                if pi in matched_pred:
                    continue
                if abs((t - p).total_seconds()) <= tolerance_s:
                    matched_true.add(ti)
                    matched_pred.add(pi)
                    break
        total_matched += len(matched_true)

        if verbose:
            print(f"{sid}: true={len(true_starts)} pred={len(pred_starts)} matched={len(matched_true)}")

    precision = total_matched / total_pred_boundaries if total_pred_boundaries else 0.0
    recall = total_matched / total_true_boundaries if total_true_boundaries else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    print(f"\nsessions evaluated: {len(sessions)}")
    print(f"min_segment_s={min_segment_s} tolerance_s={tolerance_s}")
    print(f"true boundaries: {total_true_boundaries}  pred boundaries: {total_pred_boundaries}  matched: {total_matched}")
    print(f"precision={precision:.3f} recall={recall:.3f} f1={f1:.3f}")
    print(f"avg true segments/session: {total_true_segs/len(sessions):.1f}  avg pred segments/session: {total_pred_segs/len(sessions):.1f}")
    return precision, recall, f1


if __name__ == "__main__":
    evaluate()
