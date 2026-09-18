import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from labeler import tokenize, segment_route_tokens, cluster_segments  # noqa: E402


def make_segment(events):
    return {"events": events}


def make_event(app_name=None, window_title=None, extracted=None, url=None):
    ctx = {}
    if app_name or window_title:
        ctx["active_app"] = {"app_name": app_name, "window_title": window_title}
    if extracted:
        ctx["extracted_text"] = {"text": extracted}
    payload = {}
    if url:
        payload["url"] = url
    return {"event_type": "mouse_click", "context": ctx, "payload": payload}


class TestTokenize(unittest.TestCase):
    def test_ascii_words(self):
        self.assertEqual(tokenize("Hello World_1"), ["hello", "world_1"])

    def test_cjk_becomes_bigrams(self):
        toks = tokenize("給与変更")
        self.assertEqual(toks, ["給与", "与変", "変更"])

    def test_single_cjk_char_kept_whole(self):
        self.assertEqual(tokenize("財"), ["財"])

    def test_empty_input(self):
        self.assertEqual(tokenize(""), [])
        self.assertEqual(tokenize(None), [])


class TestRouteTokens(unittest.TestCase):
    def test_extracts_route_slug_from_url(self):
        seg = make_segment([make_event(url="http://127.0.0.1:5132/#/payroll-items")])
        self.assertEqual(segment_route_tokens(seg), ["payroll-items"])

    def test_no_route_when_no_hash_path(self):
        seg = make_segment([make_event(url="http://127.0.0.1:5132/")])
        self.assertEqual(segment_route_tokens(seg), [])


class TestClusterSegments(unittest.TestCase):
    def test_empty_input(self):
        self.assertEqual(cluster_segments([]), [])

    def test_single_segment_gets_a_label(self):
        segs = [make_segment([make_event(app_name="Chrome", extracted="経費精算")])]
        labels = cluster_segments(segs)
        self.assertEqual(len(labels), 1)

    def test_distinct_routes_prefer_different_clusters(self):
        segs = [
            make_segment([make_event(url="http://x/#/payroll-items") for _ in range(3)]),
            make_segment([make_event(url="http://x/#/payroll-items") for _ in range(3)]),
            make_segment([make_event(url="http://x/#/onboarding") for _ in range(3)]),
            make_segment([make_event(url="http://x/#/onboarding") for _ in range(3)]),
        ]
        labels = cluster_segments(segs)
        self.assertEqual(labels[0], labels[1])  # both payroll-items
        self.assertEqual(labels[2], labels[3])  # both onboarding
        self.assertNotEqual(labels[0], labels[2])  # different routes


if __name__ == "__main__":
    unittest.main()
