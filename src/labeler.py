"""Assign process labels to segments via TF-IDF signature + clustering.

No ground truth is available on Dataset B, so labeling has to work from
surface signal only: which apps a segment touched, and what text appeared
on screen (window titles + context.extracted_text) while it ran. Japanese
text has no whitespace word boundaries, so ASCII runs are split like normal
words while CJK runs are turned into character bigrams - a cheap stand-in
for real tokenization (no offline MeCab/fugashi dependency) that still lets
TF-IDF pick out repeated multi-character terms (process names, field labels).
"""
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import AgglomerativeClustering

_ASCII_WORD = re.compile(r"[A-Za-z0-9_]+")
_CJK_RUN = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]+")


def tokenize(text):
    if not text:
        return []
    tokens = []
    tokens.extend(w.lower() for w in _ASCII_WORD.findall(text))
    for run in _CJK_RUN.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def _extract_texts(e):
    """Pull every text field worth signaling on from one event."""
    out = []
    ctx = e.get("context", {}) or {}
    app = ctx.get("active_app") or {}
    if app.get("window_title"):
        out.append(app["window_title"])
    if app.get("app_name"):
        out.append("app:" + app["app_name"])
    extracted = ctx.get("extracted_text")
    if isinstance(extracted, dict) and extracted.get("text"):
        out.append(extracted["text"])
    elif isinstance(extracted, str):
        out.append(extracted)
    payload = e.get("payload", {}) or {}
    if e.get("event_type") == "window_title_change" and payload.get("new_title"):
        out.append(payload["new_title"])
    if e.get("event_type") == "browser_navigation":
        for k in ("url", "to_url", "title"):
            if payload.get(k):
                out.append(str(payload[k]))
    tab = ctx.get("active_browser_tab")
    if isinstance(tab, dict):
        if tab.get("title"):
            out.append(tab["title"])
        if tab.get("url"):
            out.append(tab["url"])
    return out


def segment_signature_tokens(segment):
    """Bag of tokens representing one segment, for TF-IDF."""
    tokens = []
    for e in segment["events"]:
        for text in _extract_texts(e):
            tokens.extend(tokenize(text))
    return tokens


def cluster_segments(segments, distance_threshold=0.6, min_df=1):
    """Assign a cluster id (int) to each segment, in place-compatible order.

    Returns a list of cluster ids parallel to `segments`. Segments whose
    signature is empty (no text/app signal at all - shouldn't normally
    happen since every event has an active_app) get their own singleton
    cluster rather than being silently dropped.
    """
    if not segments:
        return []

    docs = [" ".join(segment_signature_tokens(s)) for s in segments]

    non_empty_idx = [i for i, d in enumerate(docs) if d.strip()]
    if len(non_empty_idx) < 2:
        return list(range(len(segments)))

    vectorizer = TfidfVectorizer(min_df=min_df, sublinear_tf=True)
    X = vectorizer.fit_transform([docs[i] for i in non_empty_idx])

    n_docs = X.shape[0]
    if n_docs < 2:
        sub_labels = [0] * n_docs
    else:
        clustering = AgglomerativeClustering(
            n_clusters=None,
            distance_threshold=distance_threshold,
            metric="cosine",
            linkage="average",
        )
        sub_labels = clustering.fit_predict(X.toarray())

    labels = [-1] * len(segments)
    for local_i, orig_i in enumerate(non_empty_idx):
        labels[orig_i] = int(sub_labels[local_i])

    next_id = max(sub_labels) + 1 if len(non_empty_idx) else 0
    for i, lab in enumerate(labels):
        if lab == -1:
            labels[i] = int(next_id)
            next_id += 1

    return labels
