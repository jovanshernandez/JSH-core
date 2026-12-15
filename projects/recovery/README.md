# Order recovery drill

**Can checkout safely reopen after a database failure?** A restored database can contain the right number of orders and still show the wrong amounts. This drill checks every order against a separate acceptance ledger, then places one more test order and verifies it survives a reconnect.

## Run the exercise

Use Python 3.12 or newer with SQLite support. Everything runs in a new temporary directory with synthetic data. The exercise needs no credentials, cloud resources or external packages.

```sh
cd projects/recovery
python3 demo.py
python3 -m unittest discover -v
```

A successful run prints a JSON report and exits with status 0. Any failed objective returns status 1. Capture the report in CI to compare runs. The temporary database and event journal are removed on exit.

| Milestone | Expected evidence |
| --- | --- |
| Snapshot | SQLite backs up 120 orders. The primary accepts another 20 before the simulated outage. |
| Restore | After the synthetic primary is removed, the drill checks the backup digest, restores to a fresh file and verifies database integrity. |
| Replay | Twenty unique events and one retry produce 140 orders. A repeated ID with a different amount stops recovery. |
| Reconciliation | Every ID and amount must match the pre-outage ledger. Only the verifier reads the ledger. |
| Return to service | Order 141 is committed to the isolated database and read back from a new connection. |

Journal records must be pairs of positive signed 64-bit integers for order ID and amount in cents. Validation rejects nulls, booleans, fractional values and malformed records before replay. Each SQLite copy checks a five-second deadline between batches of pages and lock retries. This bounds SQLite retry loops. A blocked operating system call can still delay completion.

The drill uses a private staging directory and publishes a verified database with a hard link on the same filesystem. A failed reconciliation leaves the destination available for a fresh attempt. An existing destination is preserved. Filesystem and SQLite errors appear as sanitized failure categories in the JSON report.

### Define success with the business owner

- **Recovery point objective (RPO)** — The fallback snapshot may be at most 30 seconds old. The simulated clock advances one second per order. The default gap is 20 seconds. This policy guards against losing access to the journal as well.
- **Data correctness** — With the journal available, every accepted order must be present exactly once with the original amount. A successful replay does not waive a stale snapshot.
- **Recovery time objective (RTO)** — The local exercise allows five seconds from the start of checksum verification through the final read. A monotonic clock measures elapsed time. The gate evaluates the full duration before rounding the displayed value.

These targets are examples. A production exercise should include detection, escalation, provisioning, data transfer, traffic switching and customer-facing checks in its recovery window.

## Challenge the result

Run one command at a time. Each deliberately fails and returns a JSON explanation in `failures`.

| Command | Expected result | Operator decision |
| --- | --- | --- |
| `python3 demo.py --fault stale-snapshot` | 50 seconds of exposure even after replay succeeds | Review backup cadence and verify a newer restore point. |
| `python3 demo.py --fault corrupt-backup` | Checksum mismatch before restore | Quarantine the copy and select a verified backup. |
| `python3 demo.py --fault missing-event` | 139 of 140 orders recovered | Find the missing receipt and reconcile the source journal. |
| `python3 demo.py --fault changed-event` | All 140 IDs present, one amount wrong | Keep writes paused until the discrepancy is resolved. |

A release owner should review the evidence before routing traffic. This program has no traffic switch, production credentials or connection to a payment provider.

## Apply the pattern on AWS or Azure

| Step | AWS design option | Azure design option |
| --- | --- | --- |
| Run an isolated restore | Restore an RDS database to a separate instance | Restore an Azure SQL Database to a separate database |
| Reconcile accepted events | Replay an independently retained S3 journal | Replay an independently retained Blob Storage journal |
| Keep an operational record | Publish duration, snapshot age and mismatches to CloudWatch | Publish the same measurements to Azure Monitor |

These are design options for a follow-up exercise. Both require provider-specific adapters, restricted identities, a trustworthy journal, independent evidence of accepted orders and a tested cleanup plan. The local lab uses one machine and a synthetic journal. It does not establish cross-region durability, cloud recovery times or resilience to loss of the underlying storage.

### Architecture review

The drill exercises **reliability** through a real restore, **operational excellence** through repeatable fault injection, and **performance efficiency** through a timed acceptance check. For **security**, the lab uses only synthetic data and disposable files. A production design also needs protected checksums and access separation. For **cost optimization** and **sustainability**, measure the storage and compute consumed per drill and expire isolated recovery environments after evidence collection.
