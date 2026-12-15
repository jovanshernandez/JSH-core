import unittest
from dataclasses import replace

from demo import Checkout, Span, analyze, investigate, prometheus, replay, window


class CheckoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(replay("incident"))
        cls.report = analyze(cls.rows)

    def test_healthy(self):
        report = analyze(replay("healthy"))
        self.assertEqual(report["state"], "quiet")
        self.assertIsNone(report["evidence"])
        self.assertEqual(report["windows"]["60m"]["burn"], 0)

    def test_incident(self):
        short, long = (self.report["windows"][key] for key in ("5m", "60m"))
        self.assertEqual(self.report["state"], "page")
        self.assertEqual((short["slow_successes"], short["errors"], short["bad"]), (50, 50, 100))
        self.assertEqual(short["burn"], 200)
        self.assertAlmostEqual(long["burn"], 100 / 6)
        self.assertLess(long["p95_ms"], 500)
        self.assertGreater(short["p95_ms"], 500)

    def test_recovered_hour_still_hot(self):
        report = analyze(replay("recovered"))
        self.assertEqual(report["state"], "quiet")
        self.assertGreater(report["windows"]["60m"]["burn"], 14.4)
        self.assertEqual(report["windows"]["5m"]["burn"], 0)
        self.assertIsNone(report["evidence"])

    def test_short_burst_alone(self):
        report = analyze(list(replay("healthy"))[:-100] + self.rows[-100:])
        self.assertGreater(report["windows"]["5m"]["burn"], 14.4)
        self.assertEqual(report["state"], "quiet")

    def test_coverage(self):
        self.assertEqual(analyze(self.rows[100:])["state"], "unknown")
        self.assertEqual(analyze([])["state"], "unknown")
        self.assertIsNone(analyze([])["windows"]["5m"]["burn"])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            analyze(self.rows + self.rows[:1])

    def test_boundaries(self):
        row = Checkout("a", 3300, 200, 500, ())
        self.assertEqual(row.outcome, "good")
        self.assertEqual(replace(row, elapsed_ms=501).outcome, "slow")
        self.assertEqual(replace(row, status=503, elapsed_ms=501).outcome, "error")
        self.assertEqual(window([row, replace(row, second=3600)], 3600, 5)["requests"], 1)

    def test_trace(self):
        evidence = self.report["evidence"]
        self.assertEqual(evidence["dependency"], "payment")
        self.assertEqual(evidence["affected_requests"], 100)
        self.assertIn(evidence["example"]["trace_id"], {r.trace_id for r in self.rows})
        failed = Span("inventory", 100, 503)
        row = Checkout("x", 3599, 500, 400, (failed, failed))
        result = investigate([row])
        self.assertEqual((result["dependency"], result["affected_requests"]), ("inventory", 1))
        self.assertIsNone(investigate([replace(row, spans=())]))

    def test_metric_cardinality(self):
        lines = list(prometheus(self.report))
        self.assertIn('checkout_burn{window="5m"} 200.0', lines)
        self.assertIn('checkout_alert_state{state="page"} 1', lines)
        self.assertNotIn("trace", "\n".join(lines))
        self.assertEqual(len([s for s in lines if not s.startswith("#")]), 15)
