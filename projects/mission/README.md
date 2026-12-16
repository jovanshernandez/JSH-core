# Mission · Checkout health

**How much order value is exposed while payments fail?** [Try the browser simulation](https://core.jshlabs.dev/demo/). Each visitor gets independent synthetic traffic. For real HTTP requests, failures and telemetry, use the local stack below.

## Run a three-minute incident exercise

From the repository root with Docker Compose v2 and Python 3.12, run `make mission`. The first run downloads images and Python packages. No cloud account, API key or payment credentials are needed.

1. Open the [executive dashboard](http://127.0.0.1:18080/) and allow a minute for the rolling window to fill. The generator attempts four orders per second.
2. Choose **Payment delay**. Payment takes 780–920 ms. Look for p95 above the 500 ms target even when orders still complete.
3. Select **Partial failure** to reject every third attempt, then **Full outage** to return HTTP 503 for all new attempts. Failed attempts multiplied by a synthetic $75 order value indicate exposure. Retries, abandoned carts and actual revenue are outside the model.
4. Select a failed request and follow its trace into Grafana. Compare the checkout span to its payment child. In the [operations dashboard](http://127.0.0.1:13000/d/core-checkout/core-c2b7-checkout), compare the error rate with the checkout logs. Allow a few seconds for ingestion.
5. Select **Healthy** or wait for the 60-second fault timer. Confirm fresh HTTP 200 responses. Prior failures age out of the one-minute totals while the chart preserves two minutes of context.

## Check the evidence

Run `make mission-check` when healthy. The check injects a brief outage, restores service, checks the Prometheus counter and matches the same failed request in Loki and Tempo. Run `make unit` for offline tests. Use `make mission-down` to stop the lab.

The generator calls a loopback HTTP payment handler. Prometheus scrapes checkout metrics directly. OpenTelemetry sends logs and traces through the collector to Loki and Tempo. Grafana queries all three stores. The executive view reads the application's rolling counters independently, so check the telemetry pipeline separately before trusting it during a drill.

Only the checkout dashboard and Grafana publish host ports, both on IPv4 loopback. Anyone with local access can run scenarios and view synthetic data. Keep these ports private. This disposable lab has no production authentication or durable incident archive. The public site uses the static files in `web/` with browser-generated data and has no control path to the containers.

For an offline exercise in alert thresholds and error budgets, see the [SLO lab](../observability/).
