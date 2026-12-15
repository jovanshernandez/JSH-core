from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import demo


class RecoveryTests(unittest.TestCase):
    def test_restores_all_orders_and_accepts_next_order(self):
        report = demo.run()
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["snapshot_orders"], 120)
        self.assertEqual(report["replayed_orders"], 20)
        self.assertEqual(report["duplicate_events_skipped"], 1)
        self.assertEqual(report["recovered_orders"], 140)
        self.assertTrue(report["new_order_verified"])

    def test_stale_backup_fails_even_after_full_replay(self):
        report = demo.run("stale-snapshot")
        self.assertTrue(report["new_order_verified"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["snapshot_age_seconds"], 50)
        self.assertIn("snapshot exceeds RPO without replay", report["failures"])

    def test_checksum_failure_stops_before_restore(self):
        report = demo.run("corrupt-backup")
        self.assertFalse(report["passed"])
        self.assertNotIn("snapshot_orders", report)
        self.assertIn("snapshot checksum mismatch", report["failures"])

    def test_missing_event_prevents_promotion(self):
        report = demo.run("missing-event")
        self.assertEqual(report["recovered_orders"], 139)
        self.assertFalse(report["new_order_verified"])
        self.assertFalse(report["passed"])

    def test_amount_change_caught_even_when_counts_match(self):
        report = demo.run("changed-event")
        self.assertEqual(report["recovered_orders"], 140)
        self.assertFalse(report["passed"])
        self.assertIn("recovered orders differ from acceptance ledger", report["failures"])

    def test_conflicting_retry_is_rejected(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            backup, checksum, journal, baseline, _ = demo.prepare(root, "none")
            events = json.loads(journal.read_text(encoding="utf-8"))
            events[-1][1] += 1
            journal.write_text(json.dumps(events), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicting"):
                demo.recover(backup, checksum, journal, root / "target.db", baseline, {})

    def test_rto_boundary(self):
        for duration, expected in ((5, True), (5.001, False)):
            with self.subTest(duration=duration):
                report = demo.run(clock=iter([0, duration]).__next__)
                self.assertEqual(report["passed"], expected)
