"""Local deterministic tests. No collector, credentials or cloud account required."""
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import threading
import unittest
from unittest.mock import patch

import checkout as app


@contextmanager
def endpoint(handler):
    with app.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(.02,))
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def call(port, method, path, headers=None, data=None):
    client = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        client.request(method, path, body=data, headers=headers or {})
        response = client.getresponse()
        return response.status, json.loads(response.read())
    finally:
        client.close()


class CheckoutTests(unittest.TestCase):
    def test_p95_and_order_totals(self):
        rows = [{"duration_ms": i, "outcome": "ok"} for i in range(1, 19)]
        rows += [{"duration_ms": 600, "outcome": "slow"},
                 {"duration_ms": 700, "outcome": "error"}]
        self.assertEqual(app.summarize(rows), dict(
            total=20, ok=18, slow=1, error=1, p95_ms=600, good_pct=90,
            success_pct=95, revenue_cents=19 * 7500, at_risk_cents=7500))

    def test_auto_recovery_and_expiry(self):
        now = 0
        lab = app.Ledger(clock=lambda: now)
        lab.change("outage")
        lab.record(dict(trace_id="a", duration_ms=100, outcome="error"))
        now = 59.9
        self.assertEqual(lab.mode(), ("outage", 1))
        self.assertEqual(lab.status()["error"], 1)
        now = 60
        self.assertEqual(lab.mode(), ("healthy", 0))
        self.assertEqual(lab.status()["total"], 0)

    @patch("checkout.time.time", return_value=200)
    def test_history_excludes_current_second_and_old_events(self, _):
        lab = app.Ledger()
        for t in [79, 80, 80, 199, 200]:
            lab.record(dict(ts=t, duration_ms=100, outcome="ok"))
        self.assertEqual([(p["ts"], p["total"]) for p in lab.history()["points"]],
                         [(80, 2), (199, 1)])

    def test_fault_patterns_over_loopback(self):
        with endpoint(app.Payment) as port, patch("checkout.time.sleep") as sleep:
            for name, n, expected in [("healthy", 3, 200), ("errors", 3, 503),
                                      ("errors", 4, 200), ("outage", 4, 503), ("slow", 2, 200)]:
                code, _ = call(port, "POST", "/payment",
                               {"X-Scenario": name, "X-Sequence": str(n)})
                self.assertEqual(code, expected)
                delay = sleep.call_args.args[0]
                self.assertEqual(delay > .5, name == "slow")

    def test_controls_are_local_and_bounded(self):
        with endpoint(app.Dashboard) as port, patch("checkout.ledger", app.Ledger()):
            path = "/api/scenario/outage"
            valid = {"X-Lab": "1", "Content-Type": "application/json"}
            for changes in [{"Origin": "https://other.example"}, {"Sec-Fetch-Site": "cross-site"},
                            {"Host": "untrusted.example"}, {"Content-Type": "text/plain"},
                            {"X-Lab": "0"}]:
                self.assertEqual(call(port, "POST", path, valid | changes, "{}")[0], 403)
            self.assertEqual(call(port, "POST", path, valid, '{"duration":999}')[0], 400)
            self.assertEqual(call(port, "POST", path + "2", valid, "{}")[0], 404)
            self.assertEqual(call(port, "GET", "/api/status")[1]["scenario"], "healthy")
            self.assertEqual(call(port, "POST", path, valid, "{}")[1]["scenario"], "outage")
            self.assertEqual(call(port, "GET", "/../app/checkout.py")[0], 404)
            self.assertEqual(call(port, "POST", "/api/scenario/healthy", valid, "{}")[0], 200)


if __name__ == "__main__":
    unittest.main()
