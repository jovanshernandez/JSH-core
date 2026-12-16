"""Run against a healthy local Compose lab. Simulate an outage and verify recovery."""
import json
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

APP = "http://127.0.0.1:18080/api/"
GRAFANA = "http://127.0.0.1:13000/api/"


def fetch(url, post=False):
    headers = {"Accept": "application/json"}
    if post:
        headers.update({"Content-Type": "application/json", "X-Lab": "1"})
    with urlopen(Request(url, b"{}" if post else None, headers), timeout=5) as response:
        return json.load(response)


def proxy(path, **query):
    suffix = "?" + urlencode(query) if query else ""
    return fetch(GRAFANA + "datasources/proxy/uid/" + path + suffix)


def wait(label, check, seconds=45):
    deadline = time.monotonic() + seconds
    error = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                print("PASS", label, flush=True)
                return result
        except (URLError, ConnectionError, TimeoutError) as exc:
            error = exc
        time.sleep(1)
    raise RuntimeError("Timed out waiting for " + label) from error


def errors():
    rows = proxy("prometheus/api/v1/query", query='checkout_requests_total{outcome="error"}')
    return [float(row["value"][1]) for row in rows["data"]["result"]]


def latest(scenario, status):
    snapshot = fetch(APP + "status")
    rows = snapshot["latest"]
    if rows and rows[0]["scenario"] == scenario and rows[0]["status"] == status:
        return rows[0]["trace_id"]


def linked(trace):
    batches = proxy("tempo/api/traces/" + trace)["batches"]
    spans = {s["name"]: s for batch in batches for scope in batch["scopeSpans"]
             for s in scope["spans"]}
    return ("payment" in spans and "checkout" in spans
            and spans["payment"]["parentSpanId"] == spans["checkout"]["spanId"])


def main():
    wait("Grafana dashboard", lambda: fetch(GRAFANA + "dashboards/uid/core-checkout"))
    before = sum(wait("Prometheus baseline", errors))
    if fetch(APP + "status")["scenario"] != "healthy":
        raise RuntimeError("Active scenario. Wait for it to finish before testing.")
    try:
        fetch(APP + "scenario/outage", post=True)
        trace = wait("Checkout 503", lambda: latest("outage", 503), seconds=10)
    finally:
        fetch(APP + "scenario/healthy", post=True)
    wait("Checkout 200 after reset", lambda: latest("healthy", 200))
    wait("Prometheus errors increased", lambda: sum(errors()) > before)
    wait("Loki error log", lambda: proxy("loki/loki/api/v1/query_range",
         query='{service_name="checkout"} |= "' + trace + '" |= "outage"')["data"]["result"])
    wait("Tempo payment child span", lambda: linked(trace))
    print("Verified failure trace", trace)


if __name__ == "__main__":
    main()
