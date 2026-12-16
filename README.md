# jsh-core

**Platform engineering from [CORE](https://core.jshlabs.dev/) · Cloud Operations & Reliability Engineering**

What happens to an order when a payment service slows down, a database fails, or a team moves its archive to another cloud? These independent labs use one business process to explore those decisions. The examples use synthetic data and mocked cloud providers.

**[Try the executive dashboard](https://core.jshlabs.dev/demo/)** · Trigger a browser simulation or run the [live local checkout lab](projects/mission/) with Docker Compose.

| Client question | Project | Evidence to inspect |
| --- | --- | --- |
| Which orders are at risk during a payment incident? | [Mission](projects/mission/) | Live failures, executive dashboard and linked logs, metrics and traces |
| How many checkouts are affected, and where is the delay? | [Checkout observability](projects/observability/) | Request telemetry, service objectives, dependency and trace evidence |
| Can we trust the orders we restored? | [Recovery drill](projects/recovery/) | A real local database restore, time and data loss checks, failure tests |
| Can two clouds meet the same storage requirements? | [Order archive baseline](projects/landing-zone/) | AWS and Azure Terraform definitions, provider-specific controls and mocked tests |

## Run the labs

Use Python 3.12 and Terraform 1.17.3. The first Terraform initialization downloads providers. No cloud credentials or paid infrastructure are required.

```sh
git clone https://github.com/jovanshernandez/jsh-core.git
cd jsh-core
make demo       # Run both local scenarios
make test       # Run Python and mocked infrastructure tests
```

Run an individual lab with `make observe`, `make recover` or `make archive`. Inspect the [continuous integration runs](https://github.com/jovanshernandez/jsh-core/actions) for reproducible checks. No workflow deploys to a cloud account.

## How CORE works with your team

Start with one customer journey. Agree on an acceptable delay and what data the business can afford to lose. Build those limits into automated checks, rehearse the response and revisit the results after each significant architecture change.

[Explore our engineering domains and client workshop](docs/field-guide.md) · [See CORE projects](https://core.jshlabs.dev/work/)

The labs are reference implementations. They share a scenario and run independently. Production readiness requires a review of your workloads, access policies, recovery objectives and cloud environment. No customer systems or results are represented.
