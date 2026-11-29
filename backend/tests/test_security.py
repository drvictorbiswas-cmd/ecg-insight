"""Regression tests for the security middleware in ``app.main``.

These lock in the behaviour that is easy to lose in a refactor:

* every API response carries the hardening headers;
* clinical responses (report / analyse / share / shared) are never cacheable;
* the analyse limit actually returns 429 with a ``Retry-After``, while the
  unauthenticated health/model-card probes stay exempt.

Run: .venv/bin/python -m unittest discover -s backend/tests -v
Requires ``httpx`` (see backend/requirements-dev.txt) for starlette's TestClient.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import main as api  # noqa: E402

EXPECTED_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "permissions-policy": "geolocation=(), microphone=(), camera=()",
    "cross-origin-resource-policy": "same-origin",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
}

CLINICAL_PATHS = (
    "/api/report/missing",
    "/api/report/missing/pdf",
    "/api/shared/not.a.token",
)


class SecurityMiddlewareTests(unittest.TestCase):
    def setUp(self) -> None:
        api._RATE.clear()
        api._STORE.clear()
        api._SHARES.clear()
        self._budget_analyze = api.RATE_MAX_ANALYZE
        self._budget_all = api.RATE_MAX
        self.client = TestClient(api.app)

    def tearDown(self) -> None:
        api.RATE_MAX_ANALYZE = self._budget_analyze
        api.RATE_MAX = self._budget_all
        api._RATE.clear()
        self.client.close()

    def _post_empty_analyze(self):
        return self.client.post(
            "/api/analyze", files={"file": ("empty.csv", b"", "text/csv")}
        )

    def test_security_headers_on_every_api_response(self) -> None:
        paths = ("/api/health", "/api/model/card") + CLINICAL_PATHS
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertLess(response.status_code, 500)
                for name, expected in EXPECTED_HEADERS.items():
                    self.assertEqual(response.headers.get(name), expected, path)

    def test_security_headers_on_analyze_rejection(self) -> None:
        response = self._post_empty_analyze()
        self.assertEqual(response.status_code, 400)
        for name, expected in EXPECTED_HEADERS.items():
            self.assertEqual(response.headers.get(name), expected, name)

    def test_clinical_routes_are_not_cacheable(self) -> None:
        responses = [self.client.get(path) for path in CLINICAL_PATHS]
        responses.append(self.client.post("/api/share/missing"))
        responses.append(self._post_empty_analyze())
        for response in responses:
            with self.subTest(status=response.status_code):
                self.assertLess(response.status_code, 500)
                cache = response.headers.get("cache-control", "")
                self.assertIn("no-store", cache)
                self.assertIn("private", cache)
                self.assertEqual(response.headers.get("pragma"), "no-cache")

    def test_health_and_model_card_are_not_marked_no_store(self) -> None:
        for path in ("/api/health", "/api/model/card"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                for name, expected in EXPECTED_HEADERS.items():
                    self.assertEqual(response.headers.get(name), expected, name)

    def test_analyze_rate_limit_returns_429_with_retry_after(self) -> None:
        api.RATE_MAX_ANALYZE = 3
        api._RATE.clear()
        codes = [self._post_empty_analyze().status_code for _ in range(3)]
        self.assertEqual(codes, [400, 400, 400], "requests under the limit must pass")

        blocked = self._post_empty_analyze()
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("detail", blocked.json())
        retry_after = blocked.headers.get("retry-after")
        self.assertIsNotNone(retry_after)
        self.assertGreater(int(retry_after), 0)
        for name, expected in EXPECTED_HEADERS.items():
            self.assertEqual(blocked.headers.get(name), expected, name)

    def test_rate_limit_is_per_client(self) -> None:
        api.RATE_MAX_ANALYZE = 1
        api._RATE.clear()
        self.assertEqual(self._post_empty_analyze().status_code, 400)
        self.assertEqual(self._post_empty_analyze().status_code, 429)
        api._RATE.clear()  # a different client has its own bucket
        self.assertEqual(self._post_empty_analyze().status_code, 400)

    def test_health_is_exempt_from_rate_limiting(self) -> None:
        api.RATE_MAX = 1
        api.RATE_MAX_ANALYZE = 1
        api._RATE.clear()
        for _ in range(4):
            self.assertEqual(self.client.get("/api/health").status_code, 200)
            self.assertEqual(self.client.get("/api/model/card").status_code, 200)


if __name__ == "__main__":
    unittest.main()
