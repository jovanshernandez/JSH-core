"""Low-cardinality metrics and trace-correlated synthetic payment events."""
from contextlib import contextmanager
import json
import os
import time

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4318").rstrip("/")
resource = Resource.create({"service.name": "checkout"})
tracing = TracerProvider(resource=resource)
tracing.add_span_processor(BatchSpanProcessor(
    OTLPSpanExporter(endpoint=endpoint + "/v1/traces"), schedule_delay_millis=1000))
tracer = tracing.get_tracer("mission")

logs = LoggerProvider(resource=resource)
logs.add_log_record_processor(BatchLogRecordProcessor(
    OTLPLogExporter(endpoint=endpoint + "/v1/logs"), schedule_delay_millis=1000))
logger = logs.get_logger("mission")

requests = Counter("checkout_requests_total", "Synthetic checkout attempts", ["outcome"])
duration = Histogram("checkout_duration_seconds", "End-to-end checkout duration",
                     buckets=(.05, .075, .1, .125, .2, .5, .75, .85, .95, 1, 2, 5))
for label in ("ok", "slow", "error"):
    requests.labels(label)


def metrics():
    return generate_latest(), CONTENT_TYPE_LATEST


@contextmanager
def trace_request(scenario):
    with tracer.start_as_current_span("checkout", kind=trace.SpanKind.SERVER) as span:
        span.set_attribute("scenario", scenario)
        yield f"{span.get_span_context().trace_id:032x}"


@contextmanager
def payment_span():
    with tracer.start_as_current_span("payment", kind=trace.SpanKind.CLIENT) as span:
        span.set_attribute("server.address", "payment")
        yield lambda status: response(span, status)


def response(span, status):
    span.set_attribute("http.response.status_code", status)
    if status >= 500:
        span.set_status(trace.StatusCode.ERROR)


def observe(row):
    requests.labels(row["outcome"]).inc()
    duration.observe(row["duration_ms"] / 1000)
    span = trace.get_current_span()
    response(span, row["status"])
    attributes = {k: row[k] for k in ("scenario", "outcome", "status", "duration_ms")}
    span.set_attributes(attributes)
    logger.emit(timestamp=time.time_ns(), body=json.dumps(row, separators=(",", ":")),
                severity_text={"ok": "INFO", "error": "ERROR", "slow": "WARN"}[row["outcome"]],
                attributes=attributes)
