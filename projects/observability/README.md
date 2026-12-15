# Checkout observability

**Would you page the on-call engineer if the hourly latency chart looked healthy?**

In this synthetic incident the hourly p95 is 237 ms. In the final five minutes, 100 of 500 checkout attempts either fail or take too long. The lab follows affected requests from an alert to an individual payment call. It cannot identify individual customers.

## Run the drill

From this directory with Python 3.12+ and the standard library, run the following commands. No credentials, network, payment processor or cloud resources are involved.

```sh
python3 demo.py --scenario healthy
python3 demo.py
python3 demo.py --scenario recovered
python3 -m unittest discover
```

| Scenario | Bad attempts in 5 min | Burn over 5 min | Burn over 60 min | Decision |
| --- | ---: | ---: | ---: | --- |
| Healthy | 0 | 0× | 0× | Quiet |
| Incident | 100 | 200× | 16.67× | Page |
| Recovered | 0 | 0× | 16.67× | Quiet |

A `passed` value of `true` means the replay produced its expected decision. In the incident, a successful exercise raises a page. No actual notification is sent.

## How the alert works

We set an illustrative service level objective of 99.9% successful checkouts within 500 ms over 30 days. Every replay generates 6,000 root events in one simulated hour. A failed request that is also slow counts once. A slow success still consumes the budget.

```text
bad fraction = (errors + slow successes) / attempts
burn rate    = bad fraction / 0.001
page         = 5-minute burn >= 14.4 AND 60-minute burn >= 14.4
```

At constant traffic, burning at 14.4× for one hour consumes 2% of the 30-day budget. The short window checks that the problem is ongoing. This is a fast-burn signal inspired by the [Google SRE Workbook](https://sre.google/workbook/alerting-on-slos/). Long-term compliance and slow-burn alerts require a longer history.

Each minute must contain exactly 100 attempts in this fixture. Any undercount or overcount produces `unknown`, even if the hourly total looks correct. The page decision compares integer counts so a burn rate of exactly 14.4× qualifies. Duplicate trace IDs raise an error because this fixture emits exactly one checkout per trace. For real traffic, track telemetry completeness separately from customer volume and account for retries, sampling and late arrivals.

## Incident runbook

1. **Quantify impact.** Check `windows.5m` for the split between 50 errors and 50 slow successes. Compare the five-minute and hourly p95 values.
2. **Follow the request.** Inspect `evidence.example`. The first affected checkout takes 1,160 ms. Inventory takes 25 ms and the payment call returns a 504 after 1,100 ms. The remaining 35 ms is application work.
3. **Verify the hypothesis.** The analyzer ranks dependencies by the number of bad checkouts containing a failed or slow span. Check provider health, connection pools and recent changes before assigning cause. A timeout alone leaves the payment outcome uncertain.
4. **Contain the impact.** Have the authorized service owner assess rollback or traffic reduction. Reconcile uncertain payments before any retry. This exercise automates detection only.
5. **Check recovery.** Run the recovered scenario. The previous incident still appears in the hourly budget. Confirm fresh successful checkouts and record residual risk before closing an incident.

## Inspect the evidence

```sh
python3 demo.py --format prometheus
python3 demo.py --format traces | grep cd03dc91f9d935ddf2b18a61abd8f2a9
```

The first command emits [Prometheus text exposition](https://prometheus.io/docs/instrumenting/exposition_formats/) with 15 gauge series per complete snapshot. Trace IDs stay in the newline-delimited JSON produced by the second command. These are simplified synthetic spans. The lab has no running scrape endpoint or OTLP exporter.

## Adapting the pattern

| Environment | Service health | Investigation |
| --- | --- | --- |
| AWS | Publish good and total checkout counts as CloudWatch metrics. Evaluate the two windows with metric math and a composite alarm. | Instrument dependency calls with OpenTelemetry and follow the request in [CloudWatch Application Signals](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-Application-Signals.html). |
| Azure | Emit the same counts to Azure Monitor and evaluate both windows together in a scheduled query. | Correlate requests and dependencies by operation ID in [Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/app-insights-overview). |

These are integration designs. Validate each against production traffic patterns in a staging environment. Use unsampled counts for the objective, retain representative traces for diagnosis and exclude payment data from telemetry.
