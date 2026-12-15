"""Recover synthetic orders into a new SQLite database and verify the result."""

import argparse
import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

INCIDENT_SECOND = 140  # One committed order per simulated second.
FAULTS = ("none", "stale-snapshot", "corrupt-backup", "missing-event", "changed-event")
INSERT = "INSERT INTO orders (id, cents) VALUES (?, ?)"
READ = "SELECT id, cents FROM orders ORDER BY id"


class DrillFailure(ValueError):
    """Safe, fixed messages that can be shown in the report."""


def copy_database(source, destination, *, timeout=5):
    """Use the SQLite backup API in both directions, always to a fresh file."""
    deadline = time.monotonic() + timeout

    def check_deadline(status, remaining, total):
        if time.monotonic() >= deadline:
            raise DrillFailure("SQLite backup deadline exceeded")

    if destination.exists():
        raise FileExistsError(destination)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as reader:
        with closing(sqlite3.connect(destination)) as writer:
            reader.backup(writer, pages=64, progress=check_deadline, sleep=0.01)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(root, fault):
    source = root / "primary.db"
    backup = root / "snapshot.db"
    journal = root / "events.json"
    checkpoint = 90 if fault == "stale-snapshot" else 120
    expected = [(i, 1000 + (i * 17) % 300) for i in range(1, INCIDENT_SECOND + 1)]
    with closing(sqlite3.connect(source)) as db:
        db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, cents INTEGER NOT NULL)")
        with db:
            db.executemany(INSERT, expected[:checkpoint])
        copy_database(source, backup)
        checksum = digest(backup)
        with db:
            db.executemany(INSERT, expected[checkpoint:])
        # Independent acceptance evidence only. Never use this list for recovery.
        baseline = db.execute(READ).fetchall()

    events = expected[checkpoint:]
    if fault == "missing-event":
        del events[2]
    if fault == "changed-event":
        order_id, cents = events[2]
        events[2] = (order_id, cents + 1)
    events.append(events[-1])  # A repeated delivery must not duplicate an order.
    journal.write_text(json.dumps(events), encoding="utf-8")
    if fault == "corrupt-backup":
        backup.write_bytes(backup.read_bytes()[:300])
    source.unlink()  # Only the synthetic fixture in our temporary directory.
    return backup, checksum, journal, baseline, checkpoint


def recover(backup, checksum, journal, target, baseline, report):
    if digest(backup) != checksum:
        raise DrillFailure("snapshot checksum mismatch")
    events = read_events(journal)
    # A same-filesystem hard link publishes the verified file without overwriting
    # an existing recovery. SQLite has closed both handles before publication.
    with TemporaryDirectory(dir=target.parent) as staging:
        candidate = Path(staging) / "candidate.db"
        restore_candidate(backup, candidate, events, baseline, report)
        os.link(candidate, target)
    report["new_order_verified"] = True


def read_events(journal):
    try:
        events = json.loads(journal.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as exc:
        raise DrillFailure("invalid journal encoding or JSON") from exc
    if not isinstance(events, list) or not events:
        raise DrillFailure("invalid journal structure")
    for event in events:
        if (not isinstance(event, list) or len(event) != 2
                or any(type(value) is not int or not 1 <= value < 2**63 for value in event)):
            raise DrillFailure("invalid journal record")
    return events


def restore_candidate(backup, target, events, baseline, report):
    copy_database(backup, target)
    with closing(sqlite3.connect(target)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise DrillFailure("SQLite integrity check failed")
        report["snapshot_orders"] = db.execute("SELECT count(*) FROM orders").fetchone()[0]
        duplicates = 0
        with db:
            for order_id, cents in events:
                current = db.execute("SELECT cents FROM orders WHERE id = ?", (order_id,)).fetchone()
                if current is None:
                    db.execute(INSERT, (order_id, cents))
                elif current == (cents,):
                    duplicates += 1
                else:
                    raise DrillFailure("conflicting events for one order")
        actual = db.execute(READ).fetchall()
        report.update(recovered_orders=len(actual), replayed_orders=len(events) - duplicates,
                      duplicate_events_skipped=duplicates)
        if actual != baseline:
            raise DrillFailure("recovered orders differ from acceptance ledger")
        # Commit the probe and reopen the database to confirm durable visibility.
        probe = (baseline[-1][0] + 1, 1099)
        with db:
            db.execute(INSERT, probe)
    with closing(sqlite3.connect(target)) as db:
        if db.execute(READ).fetchall() != baseline + [probe]:
            raise DrillFailure("new order verification failed")


def run(fault="none", *, clock=time.monotonic):
    if fault not in FAULTS:
        raise DrillFailure("unknown fault")
    report = dict(fault=fault, passed=False, expected_orders=INCIDENT_SECOND,
                  rpo_target_seconds=30, rto_target_seconds=5,
                  new_order_verified=False, failures=[])
    phase = "setup"
    try:
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            backup, checksum, journal, baseline, checkpoint = prepare(root, fault)
            report["snapshot_age_seconds"] = INCIDENT_SECOND - checkpoint
            phase = "restore"
            start = clock()
            try:
                recover(backup, checksum, journal, root / "restored.db", baseline, report)
            finally:
                elapsed = clock() - start
                report["recovery_seconds"] = round(elapsed, 6)
                if report["snapshot_age_seconds"] > report["rpo_target_seconds"]:
                    report["failures"].append("snapshot exceeds RPO without replay")
                if elapsed > report["rto_target_seconds"]:
                    report["failures"].append("recovery exceeds RTO")
            phase = "cleanup"
    except DrillFailure as exc:
        report["failures"].append(str(exc))
    except (sqlite3.Error, OSError) as exc:
        report["failures"].append(f"{phase} failed ({type(exc).__name__})")
    report["passed"] = not report["failures"] and report["new_order_verified"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fault", choices=FAULTS, default="none")
    result = run(parser.parse_args().fault)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passed"] else 1)
