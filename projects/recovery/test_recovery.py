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

    def test_bad_journals_fail_before_publication(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            backup, checksum, journal, baseline, _ = demo.prepare(root, "none")
            events = json.loads(journal.read_text(encoding="utf-8"))
            target = root / "target.db"
            invalid = (None, {}, [], [1], [121, 1, 2], [121, True], [121, 0],
                       [121, 2**63], [121.0, 1], ["121", 1], [-1, 1], [121, None],
                       [None, events[0][1]])
            for record in invalid:
                with self.subTest(record=record):
                    journal.write_text(json.dumps([record] + events[1:]), encoding="utf-8")
                    with self.assertRaisesRegex(demo.DrillFailure, "invalid journal record"):
                        demo.recover(backup, checksum, journal, target, baseline, {})
                    self.assertFalse(target.exists())
            for payload in ("[", "{}", "null", "[]", '"text"'):
                journal.write_text(payload, encoding="utf-8")
                with self.assertRaisesRegex(demo.DrillFailure, "invalid journal"):
                    demo.recover(backup, checksum, journal, target, baseline, {})
                self.assertFalse(target.exists())

    def test_retry_after_interrupted_replay(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            backup, checksum, journal, baseline, _ = demo.prepare(root, "none")
            target = root / "target.db"
            original = journal.read_text(encoding="utf-8")
            journal.write_text(json.dumps(json.loads(original)[:-2]), encoding="utf-8")
            with self.assertRaisesRegex(demo.DrillFailure, "differ"):
                demo.recover(backup, checksum, journal, target, baseline, {})
            self.assertFalse(target.exists())
            journal.write_text(original, encoding="utf-8")
            demo.recover(backup, checksum, journal, target, baseline, {})
            fingerprint = demo.digest(target)
            with self.assertRaises(FileExistsError):
                demo.recover(backup, checksum, journal, target, baseline, {})
            self.assertEqual(fingerprint, demo.digest(target))

    def test_copy_deadline(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            backup, *_ = demo.prepare(root, "none")
            with self.assertRaisesRegex(demo.DrillFailure, "deadline"):
                demo.copy_database(backup, root / "expired.db", timeout=0)

    def test_sanitized_setup_restore_cleanup_failures(self):
        from unittest.mock import patch
        for phase, method in (("setup", "prepare"), ("restore", "recover")):
            with patch.object(demo, method, side_effect=OSError("/private/path")):
                result = demo.run()
            self.assertFalse(result["passed"])
            self.assertEqual(result["failures"], [f"{phase} failed (OSError)"])
        real_cleanup = TemporaryDirectory.cleanup

        cleaned = []

        def fail_after_cleanup(directory):
            real_cleanup(directory)
            cleaned.append(directory.name)
            if len(cleaned) == 2:
                raise PermissionError("/private/path")

        with patch.object(TemporaryDirectory, "cleanup", fail_after_cleanup):
            result = demo.run()
        self.assertFalse(result["passed"])
        self.assertEqual(result["failures"], ["cleanup failed (PermissionError)"])
