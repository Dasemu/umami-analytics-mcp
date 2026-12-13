import os
import unittest
from unittest import mock

import httpx

os.environ.setdefault("UMAMI_HOST", "https://umami.example.com")
os.environ.setdefault("UMAMI_USERNAME", "u")
os.environ.setdefault("UMAMI_PASSWORD", "p")

import server  # noqa: E402

_RealClient = httpx.Client


def _client_with(handler):
    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return _RealClient(*args, **kwargs)
    return factory


class UmamiTests(unittest.TestCase):
    def setUp(self):
        server._token = "tok"
        self.seen = []

    def run_with(self, handler, fn, *args, **kwargs):
        def wrapped(request):
            self.seen.append(request)
            return handler(request)
        with mock.patch.object(server.httpx, "Client", _client_with(wrapped)):
            return fn(*args, **kwargs)

    def test_metrics_pass_filters_and_days(self):
        out = self.run_with(lambda r: httpx.Response(200, json=[{"x": "instagram", "y": 5}]),
                            server.get_metrics, "w1", "utmSource", days=7, filters={"utmCampaign": "mentoria"})
        self.assertEqual(out, [{"x": "instagram", "y": 5}])
        p = self.seen[0].url.params
        self.assertEqual(p["type"], "utmSource")
        self.assertEqual(p["utmCampaign"], "mentoria")
        self.assertEqual(int(p["endAt"]) - int(p["startAt"]), 7 * 86_400_000)

    def test_unknown_filter_is_rejected(self):
        with self.assertRaises(ValueError):
            server.get_metrics("w1", "path", days=7, filters={"campaign": "x"})

    def test_path_falls_back_to_url_on_umami_2(self):
        def handler(r):
            if r.url.params["type"] == "path":
                return httpx.Response(400, text="Bad Request")
            return httpx.Response(200, json=[{"x": "/", "y": 3}])
        out = self.run_with(handler, server.get_metrics, "w1", "path", "2026-12-01", "2026-12-07")
        self.assertEqual(out, [{"x": "/", "y": 3}])
        self.assertEqual([r.url.params["type"] for r in self.seen], ["path", "url"])

    def test_traffic_report_collects_sections_and_errors(self):
        def handler(r):
            if r.url.path.endswith("/stats"):
                return httpx.Response(200, json={"pageviews": 10})
            if r.url.params.get("type") == "channel":
                return httpx.Response(400, text="Bad Request")
            return httpx.Response(200, json=[{"x": r.url.params["type"], "y": 1}])
        out = self.run_with(handler, server.get_traffic_report, "w1")
        self.assertEqual(out["stats"], {"pageviews": 10})
        self.assertEqual(out["pages"], [{"x": "path", "y": 1}])
        self.assertIn("channels", out["errors"])
        self.assertIn("Bad Request", out["errors"]["channels"])

    def test_relogin_on_401(self):
        calls = {"n": 0}

        def handler(r):
            if r.url.path.endswith("/auth/login"):
                return httpx.Response(200, json={"token": "new"})
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(401)
            self.assertEqual(r.headers["Authorization"], "Bearer new")
            return httpx.Response(200, json={"visitors": 4})
        self.assertEqual(self.run_with(handler, server.get_active_visitors, "w1"), 4)

    def test_range_requires_dates_or_days(self):
        with self.assertRaises(ValueError):
            server.get_website_stats("w1")


if __name__ == "__main__":
    unittest.main()
