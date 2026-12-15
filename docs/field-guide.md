# A platform engineering workshop for an order service

Bring the business owner, the engineer on call and the platform lead. Pick one order that a customer paid for but cannot find. Ask each person what they would need to see before they could tell that customer what happened.

## Six consulting domains

| Domain | Decision for the client | What we build together | How we check progress |
| --- | --- | --- | --- |
| Cloud foundations and security | Which controls must follow data across providers? | A reusable storage baseline, access boundaries and an exception process | Test each required setting before a change reaches production |
| Developer platforms and automation | Which routine changes can a team safely make itself? | Versioned infrastructure modules, review gates and repeatable delivery workflows | Measure time to ship a routine change and how often a manual correction is needed |
| Observability and service objectives | When is a delay affecting the customer? | Journey-level indicators, service objectives and a route from alert to trace | Replay a known incident and check whether the team identifies the affected dependency |
| Resilience and recovery | When is it safe to accept orders again? | Recovery objectives, restore automation and data reconciliation | Time a drill, compare order contents and prove writes work after recovery |
| Performance and cloud economics | How much headroom should we pay for? | Capacity tests, per-order cost reporting and scaling policies | Compare tail latency, cost per completed order and idle compute before and after a change |
| Embedded platform operations | Who owns the next improvement? | A shared engineering backlog, named decision owners and recurring incident reviews | Re-run the drill after changes and close recurring failure modes with automated tests |

## A 20-minute client demonstration

1. **0–3 minutes · Define success.** Choose the maximum delay at checkout, acceptable loss of acknowledged orders and time to reopen. Record who can stop a release or resume writes.
2. **3–8 minutes · Diagnose.** Run [checkout observability](../projects/observability/). Compare healthy and degraded service. Ask the operator to show a trace that explains the business symptom.
3. **8–13 minutes · Recover.** Run the [order recovery drill](../projects/recovery/). Compare the snapshot with the recovered ledger. Discuss why an intact backup alone cannot account for orders placed after the snapshot.
4. **13–17 minutes · Prevent recurrence.** Open the [archive baseline](../projects/landing-zone/). Compare AWS and Azure settings and run the mocked tests. Ask which guarantees still require a live access test.
5. **17–20 minutes · Decide.** Pick one engineering change, an owner, a deadline and a measurable acceptance test. Schedule the next drill with the same business owner.

## Design review

The [AWS Well-Architected Framework](https://docs.aws.amazon.com/wellarchitected/latest/userguide/waf.html) gives the review six perspectives. The questions also apply when the implementation uses another provider.

| Pillar | Example under review | Evidence still needed from the client |
| --- | --- | --- |
| Operational excellence | Automated checks run on every pull request | Release ownership, escalation policy and rollback rehearsal |
| Security | Archive access defaults and provider-specific controls | Verify permitted and denied identities against a sandbox |
| Reliability | Restore, replay and reconcile the order ledger | Demonstrate recovery with a production-sized dataset and realistic failure boundaries |
| Performance efficiency | Request latency during a simulated checkout incident | Load-test the expected peak traffic mix and identify saturation |
| Cost optimization | Storage lifecycle decisions | Price retrieval, retained versions and regional transfer using actual volumes |
| Sustainability | Data retention and demand-driven lab execution | Track storage growth per order and compute time per batch, then validate any proposed reduction |

## Decision record

| Service | Business impact | Agreed limit | Observed result | Evidence link | Owner | Next test date |
| --- | --- | --- | --- | --- | --- | --- |
| Checkout | | | | | | |
| Order recovery | | | | | | |
| Archive | | | | | | |

Keep client evidence in the client's own environment. Use only synthetic examples in this repository.
