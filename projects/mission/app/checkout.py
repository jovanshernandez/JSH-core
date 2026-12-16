"""Self-contained checkout rehearsal. No customer data, credentials or external targets."""
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
from random import uniform
import threading
import time
from urllib.parse import urlsplit

SCENARIOS = ("healthy", "slow", "errors", "outage")
ORDER_CENTS = 7500
THRESHOLD_MS = 500
WEB = Path(os.getenv("WEB_DIR", Path(__file__).resolve().parents[1] / "web")).resolve()


def summarize(rows):
    total = len(rows)
    errors = sum(r["outcome"] == "error" for r in rows)
    slow = sum(r["outcome"] == "slow" for r in rows)
    ok = total - errors - slow
    latencies = sorted(r["duration_ms"] for r in rows)
    return dict(total=total, ok=ok, slow=slow, error=errors,
                success_pct=round(100 * (total - errors) / total, 2) if total else 0,
                good_pct=round(100 * ok / total, 2) if total else 0,
                p95_ms=latencies[math.ceil(total * .95) - 1] if total else 0,
                revenue_cents=ORDER_CENTS * (total - errors),
                at_risk_cents=ORDER_CENTS * errors)


class Ledger:
    def __init__(self, clock=time.monotonic):
        self.lock = threading.RLock()
        self.clock = clock
        self.rows = deque(maxlen=1024)
        self.scenario = "healthy"
        self.deadline = 0

    def change(self, name):
        if name not in SCENARIOS:
            raise ValueError("Unknown scenario")
        with self.lock:
            self.scenario = name
            self.deadline = self.clock() + (0 if name == "healthy" else 60)

    def mode(self):
        with self.lock:
            left = max(0, math.ceil(self.deadline - self.clock()))
            if not left:
                self.scenario = "healthy"
            return self.scenario, left

    def record(self, row):
        with self.lock:
            self.rows.append((self.clock(), row))

    def status(self):
        with self.lock:
            scenario, seconds = self.mode()
            cutoff = self.clock() - 60
            rows = [row for t, row in self.rows if t > cutoff]
        return dict(scenario=scenario, remaining_seconds=seconds, window_seconds=60,
                    latest_trace_id=rows[-1]["trace_id"] if rows else "",
                    latest=rows[-20:][::-1], **summarize(rows))

    def history(self):
        # Completed seconds only. Absent traffic stays absent instead of implying success.
        end = int(time.time())
        groups = defaultdict(list)
        with self.lock:
            for _, row in self.rows:
                if end - 120 <= row["ts"] < end:
                    groups[row["ts"]].append(row)
        return {"points": [dict(ts=t, **summarize(groups[t])) for t in sorted(groups)]}


ledger = Ledger()


class QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, value, mime="application/json"):
        data = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Payment(QuietHandler):
    """A real, loopback-only HTTP dependency with bounded synthetic faults."""
    def do_POST(self):
        mode = self.headers["X-Scenario"]
        number = int(self.headers["X-Sequence"])
        time.sleep(uniform(.78, .92) if mode == "slow" else uniform(.04, .10))
        failed = mode == "outage" or (mode == "errors" and number % 3 == 0)
        self.reply(503 if failed else 200, {"authorized": not failed})


def authorized(headers):
    if headers.get("X-Lab") != "1" or headers.get_content_type() != "application/json":
        return False
    host = headers.get("Host", "")
    if host.split(":")[0] not in ("localhost", "127.0.0.1"):
        return False
    if headers.get("Sec-Fetch-Site") not in (None, "same-origin"):
        return False
    return headers.get("Origin") in (None, "http://" + host, "https://" + host)


class Dashboard(QuietHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            return self.reply(200, {"status": "ok"})
        if path == "/api/status":
            return self.reply(200, ledger.status())
        if path == "/api/history":
            return self.reply(200, ledger.history())
        if path == "/metrics":
            from telemetry import metrics
            return self.reply(200, *metrics())
        file = (WEB / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if not file.is_relative_to(WEB) or not file.is_file():
            return self.reply(404, {"error": "Not found"})
        self.reply(200, file.read_bytes(), mimetypes.guess_type(str(file))[0] or "application/octet-stream")

    def do_POST(self):
        self.connection.settimeout(2)
        if not authorized(self.headers):
            return self.reply(403, {"error": "Use local dashboard controls"})
        if self.path not in ["/api/scenario/" + name for name in SCENARIOS]:
            return self.reply(404, {"error": "Unknown scenario"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 256 or json.loads(self.rfile.read(size)) != {}:
                raise ValueError()
        except (ValueError, TimeoutError):
            return self.reply(400, {"error": "Send an empty JSON object"})
        ledger.change(self.path.rsplit("/", 1)[1])
        self.reply(200, ledger.status())


def checkout(sequence, port):
    from telemetry import trace_request, observe, payment_span
    mode, _ = ledger.mode()
    started = time.monotonic()
    with trace_request(mode) as trace_id:
        connection = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            with payment_span() as payment:
                connection.request("POST", "/payment", headers={
                    "X-Sequence": str(sequence), "X-Scenario": mode})
                response = connection.getresponse()
                response.read()
                status = response.status
                payment(status)
        except (OSError, HTTPException):
            status = 504
        finally:
            connection.close()
        ms = round((time.monotonic() - started) * 1000)
        outcome = "error" if status != 200 else "slow" if ms > THRESHOLD_MS else "ok"
        row = dict(ts=int(time.time()), trace_id=trace_id, status=status,
                   duration_ms=ms, scenario=mode, outcome=outcome)
        ledger.record(row)
        observe(row)


def traffic(port):
    pending = deque()
    sequence = 0
    with ThreadPoolExecutor(max_workers=10) as workers:
        while True:
            while pending and (pending[0].done() or len(pending) >= 10):
                pending.popleft().result()
            sequence += 1
            pending.append(workers.submit(checkout, sequence, port))
            time.sleep(.25)


if __name__ == "__main__":
    import telemetry
    payment = ThreadingHTTPServer(("127.0.0.1", 0), Payment)
    threading.Thread(target=payment.serve_forever, daemon=True).start()
    threading.Thread(target=traffic, args=(payment.server_port,), daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8080), Dashboard).serve_forever()
