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
from collections import Counter

import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import AgglomerativeClustering

_ASCII_WORD = re.compile(r"[A-Za-z0-9_]+")
_CJK_RUN = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]+")
_URL_ROUTE = re.compile(r"#/([a-zA-Z0-9_-]+)")

# How much more the URL route (e.g. "payroll-items", "onboarding") counts
# toward clustering distance than free-text tokens. Portal route slugs are
# a much cleaner process identifier than window-title/extracted-text bag-
# of-words - spot-checking Dataset B showed segments hitting the same
# route consistently getting split into several free-text clusters (e.g.
# "payroll-items" fragmented across 5 different labels), so routes are
# vectorized separately and NOT subject to max_df pruning: unlike generic
# terms ("Microsoft", "Edge"), a route being common *is* the signal - it
# means that business process recurs often, which is exactly what we want
# to detect, not filter out.
ROUTE_WEIGHT = 3.0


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
    """Bag of free-text tokens representing one segment, for TF-IDF."""
    tokens = []
    for e in segment["events"]:
        for text in _extract_texts(e):
            tokens.extend(tokenize(text))
    return tokens


def _urls_in_event(e):
    payload = e.get("payload", {}) or {}
    ctx = e.get("context", {}) or {}
    tab = ctx.get("active_browser_tab") or {}
    for u in (payload.get("url"), payload.get("to_url"), tab.get("url")):
        if u:
            yield str(u)


def segment_route_tokens(segment):
    """Portal URL route slugs (e.g. 'payroll-items') touched by this segment."""
    tokens = []
    for e in segment["events"]:
        for url in _urls_in_event(e):
            m = _URL_ROUTE.search(url)
            if m:
                tokens.append(m.group(1))
    return tokens


def _dominant_extra_app(segment):
    """Most-used app other than the browser, if any (disambiguates names)."""
    counts = Counter()
    for e in segment["events"]:
        ctx = e.get("context") or {}
        app = (ctx.get("active_app") or {}).get("app_name")
        if app and "Edge" not in app and "Chrome" not in app:
            counts[app] += 1
    if not counts:
        return None
    return re.sub(r"[^a-z0-9]+", "_", counts.most_common(1)[0][0].lower()).strip("_")


def name_clusters(segments, cluster_ids):
    """Map numeric cluster ids to descriptive, run-stable label strings.

    Raw cluster ids are arbitrary: they change whenever the pipeline is
    re-run or the input shifts, which makes them useless as the "same
    label for the same process" identifier the deliverable asks for, and
    unreadable for anyone reviewing segments.jsonl by eye. Names are
    therefore derived from each cluster's own content - its dominant
    portal route, which is the cleanest process identifier available -
    so the same underlying process keeps the same name across runs.

    Collisions (two clusters dominated by the same route) are broken
    first by the cluster's dominant non-browser app, then by a
    deterministic index, so naming never depends on iteration order.
    """
    by_cluster = {}
    for seg, cid in zip(segments, cluster_ids):
        by_cluster.setdefault(cid, []).append(seg)

    base_names = {}
    for cid, segs in by_cluster.items():
        routes = Counter()
        for s in segs:
            routes.update(segment_route_tokens(s))
        if routes:
            base = routes.most_common(1)[0][0]
        else:
            apps = Counter()
            for s in segs:
                a = _dominant_extra_app(s)
                if a:
                    apps[a] += 1
            base = apps.most_common(1)[0][0] if apps else "unclassified"
        base_names[cid] = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_")

    # Resolve collisions deterministically.
    grouped = {}
    for cid, base in base_names.items():
        grouped.setdefault(base, []).append(cid)

    final = {}
    for base, cids in grouped.items():
        if len(cids) == 1:
            final[cids[0]] = base
            continue
        # Same dominant route: try the dominant non-browser app as a qualifier.
        qualifiers = {}
        for cid in cids:
            apps = Counter()
            for s in by_cluster[cid]:
                a = _dominant_extra_app(s)
                if a:
                    apps[a] += 1
            qualifiers[cid] = apps.most_common(1)[0][0] if apps else "browser_only"
        seen = Counter(qualifiers.values())
        # Order by size then earliest start so the index is stable, not incidental.
        ordered = sorted(cids, key=lambda c: (-len(by_cluster[c]),
                                              min(s["start"] for s in by_cluster[c])))
        used = set()
        for idx, cid in enumerate(ordered):
            qualifier = qualifiers[cid]
            # When the base name already came from the dominant app, repeating
            # it as a qualifier just yields "notepad__notepad" - fall straight
            # through to the numeric index in that case.
            if qualifier == base:
                name = f"{base}__{idx + 1}"
            else:
                name = f"{base}__{qualifier}"
                if seen[qualifier] > 1 or name in used:
                    name = f"{name}__{idx + 1}"
            used.add(name)
            final[cid] = name

    return [final[cid] for cid in cluster_ids]


def cluster_segments(segments, distance_threshold=0.5, min_df=1, max_df=0.4):
    """Assign a cluster id (int) to each segment, in place-compatible order.

    Returns a list of cluster ids parallel to `segments`. Segments whose
    signature is empty (no text/app signal at all - shouldn't normally
    happen since every event has an active_app) get their own singleton
    cluster rather than being silently dropped.
    """
    if not segments:
        return []

    docs = [" ".join(segment_signature_tokens(s)) for s in segments]
    route_docs = [" ".join(segment_route_tokens(s)) for s in segments]

    non_empty_idx = [i for i, d in enumerate(docs) if d.strip() or route_docs[i].strip()]
    if len(non_empty_idx) < 2:
        return list(range(len(segments)))

    text_corpus = [docs[i] for i in non_empty_idx]
    if any(d.strip() for d in text_corpus):
        try:
            vectorizer = TfidfVectorizer(min_df=min_df, max_df=max_df, sublinear_tf=True)
            X_text = vectorizer.fit_transform(text_corpus)
        except ValueError:
            # max_df pruned every term (tiny/degenerate corpus) - fall back to no cap.
            vectorizer = TfidfVectorizer(min_df=min_df, sublinear_tf=True)
            X_text = vectorizer.fit_transform(text_corpus)
    else:
        # Every segment in this batch has route signal but no free text at
        # all (e.g. no window titles captured) - TfidfVectorizer can't
        # build a vocabulary from all-empty strings, so skip it rather
        # than crash; the route feature matrix (below) still carries
        # the clustering signal.
        X_text = sp.csr_matrix((len(text_corpus), 0))

    route_corpus = [route_docs[i] for i in non_empty_idx]
    if any(d.strip() for d in route_corpus):
        route_vectorizer = TfidfVectorizer(min_df=1, sublinear_tf=True)
        X_route = route_vectorizer.fit_transform(route_corpus) * ROUTE_WEIGHT
        X = sp.hstack([X_text, X_route])
    else:
        X = X_text

    Xd = X.toarray()
    row_norms = (Xd ** 2).sum(axis=1) ** 0.5
    clusterable_local = [i for i in range(Xd.shape[0]) if row_norms[i] > 0]
    zero_local = [i for i in range(Xd.shape[0]) if row_norms[i] == 0]

    labels = [-1] * len(segments)

    if len(clusterable_local) >= 2:
        clustering = AgglomerativeClustering(
            n_clusters=None,
            distance_threshold=distance_threshold,
            metric="cosine",
            linkage="average",
        )
        sub_labels = clustering.fit_predict(Xd[clusterable_local])
        max_label = max(sub_labels)
    elif len(clusterable_local) == 1:
        sub_labels = [0]
        max_label = 0
    else:
        sub_labels = []
        max_label = -1

    for local_pos, local_i in enumerate(clusterable_local):
        orig_i = non_empty_idx[local_i]
        labels[orig_i] = int(sub_labels[local_pos])

    next_id = max_label + 1
    for local_i in zero_local:
        orig_i = non_empty_idx[local_i]
        labels[orig_i] = int(next_id)
        next_id += 1
    for i, lab in enumerate(labels):
        if lab == -1:
            labels[i] = int(next_id)
            next_id += 1

    return labels
