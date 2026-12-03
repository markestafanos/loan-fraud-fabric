# Real-Time Loan Fraud Detection on Microsoft Fabric

Streams loan applications from a Python Kafka producer through Azure Event Hubs into a Microsoft Fabric Eventhouse, flags fraud in real time with KQL rules, raises alerts with Activator, and loads a star schema in a Fabric SQL database that feeds a Direct Lake Power BI report with row-level security.

![Report](docs/screenshots/report.png)

## Results

All numbers come from one 60-minute run on the smallest Fabric capacity (F2). I planted known fraud in the stream and kept the answer key out of the events, so the rules never saw it.

| Metric | Result |
|---|---|
| Applications streamed | 7,485 from 6,085 customers in 60 minutes |
| Detection latency, event to alert (row rules) | p50 2.0 s, p95 3.0 s, p99 3.8 s |
| Ingestion lag, producer to Eventhouse | p50 1.7 s, p95 2.8 s |
| Recall on planted fraud | 93.8% (755 of 805) |
| Precision | 99.3% (755 of 760 flags were planted fraud) |
| Activator alerts fired | 522 |
| Batch pipeline run | about 55 s, all activities succeeded |
| Idempotency | re-running the pipeline creates 0 duplicate rows (MERGE) |

### Recall by fraud type

![Recall by scenario](docs/screenshots/kql_results.png)

| Scenario | Planted | Caught | Recall |
|---|---|---|---|
| SYNTHETIC_ID | 93 | 93 | 100% |
| UNDERAGE | 27 | 27 | 100% |
| OFFSHORE_DEVICE | 94 | 94 | 100% |
| INCOME_MISMATCH | 123 | 123 | 100% |
| APPLICATION_BURST | 209 | 195 | 93.3% |
| DEVICE_FARM | 241 | 223 | 92.5% |
| STEALTH | 18 | 0 | 0% (by design) |

- The four row rules caught every planted case.
- The velocity rules use fixed 10-minute windows. A burst that starts near the end of one window and finishes in the next gets split, so neither half reaches the threshold. That explains most of their misses. Sliding windows would fix it.
- STEALTH fraud is built to look normal, so no rule should catch it. Keeping it in the test stops the recall figure from looking better than it is. Excluding STEALTH, recall is 95.9%.

## Architecture

```
Python producer (confluent-kafka)
        |
Azure Event Hubs (Kafka endpoint)
        |
Fabric Eventstream
        |
Eventhouse (KQL)  loan_events_raw          <- Bronze
   |-- update policy -> fraud_alerts        (row rules, on every batch)
   |-- fn_velocity_alerts()                 (10-minute window rules)
   |-- Activator: query every minute -> email alert
        |
Dataflow Gen2 (x4) + Copy activities     [pipeline pl_loan_fraud_batch]
        |
Fabric SQL database
   STAGE schema    flat landing tables
   BUSINESS schema star schema, loaded by a stored procedure (MERGE)   <- Silver
   VIEW_LAYER      reporting views for SQL users                       <- Gold
        |
Direct Lake semantic model (measures + RLS) -> Power BI report
```

![Eventstream](docs/screenshots/eventstream.png)

## Fraud rules

| Rule | Type | Logic |
|---|---|---|
| INCOME_MISMATCH | Row | Loan amount over 10x annual income |
| OFFSHORE_DEVICE | Row | Device location outside Australia |
| SYNTHETIC_ID | Row | KYC pending, account under 30 days old, over $50k, not in a branch |
| UNDERAGE | Row | Applicant under 18 |
| DEVICE_FARM | Velocity | 3+ different customers on one device within 10 minutes |
| APPLICATION_BURST | Velocity | 4+ applications from one customer within 10 minutes |

Row rules run inside a KQL **update policy**, so every new batch is checked as it lands. Velocity rules need history, so they run as a function over 10-minute windows. `fn_all_alerts()` combines both into one row per application.

## Data model

![Model](docs/screenshots/model.png)

- **Fact:** `FACT_LOAN_APPLICATION`, one row per application, with the fraud flag, reason, rule type and detection seconds.
- **Dimensions:** `DIM_CUSTOMER` (SCD Type 1), `DIM_DEVICE`, `DIM_CREDIT_PROFILE`, `DIM_DATE`.
- **Load:** `BUSINESS.USP_LOAD_BUSINESS` runs four MERGE statements, so re-runs update rows instead of duplicating them.
- **Credit risk:** a credit-score band from the bureau data, kept separate from fraud.

## Batch pipeline

![Pipeline](docs/screenshots/pipeline_run.png)

Four Dataflows and two Copy activities run in parallel, then a Script activity runs the stored procedure once every load has succeeded.

## Power BI and security

- The semantic model is **Direct Lake**, reading the tables directly. Views are left out of the model so it never falls back to DirectQuery.
- Measures: Applications, Fraud Cases, Fraud Rate %, Amount at Risk, Risky Loans, P95 Detection (s), Recall %.
- **Row-level security:** NSW, VIC and QLD Risk Team roles filter `DIM_CUSTOMER[STATE]`, and the relationship carries the filter to the fact table.

![RLS role definition](docs/screenshots/rls_nsw.png)

*The NSW Risk Team role definition. Fabric's "Test as role" isn't supported for Direct Lake models that use single sign-on, so I checked the per-state numbers with View as in the model editor instead.*

## Alerting

![Activator](docs/screenshots/activator.png)

Activator runs an alert query every minute and sends an email for each new fraud alert.

## Repo layout

```
producer/   reference_data.py, generator.py, producer.py, requirements.txt
kql/        01_tables, 02_fraud_rules, 03_stage_functions, 04_metrics_and_alerts
sql/        01_stage_ddl to 06_checks
powerbi/    measures_and_rls.md
docs/       screenshots
```

## How to run it

1. Install the producer:
   ```bash
   pip install -r producer/requirements.txt
   cp .env.example .env    # add your Event Hubs namespace, topic and connection string
   python producer/reference_data.py --customers 20000
   ```
2. In Fabric, run `kql/01` to `03` in the Eventhouse, and `sql/01` to `05` in the SQL database.
3. Connect an Eventstream from Event Hubs to `loan_events_raw`.
4. Stream for an hour:
   ```bash
   python producer/producer.py --rate 2 --minutes 60
   ```
5. Run the pipeline, then `sql/06_checks.sql`, then the metrics in `kql/04_metrics_and_alerts.kql`.

## What I would do next

- Use sliding windows for the velocity rules to catch bursts that cross a window boundary.
- Turn `06_checks.sql` into a pipeline step that fails the run when a check fails.
- Deploy through a TEST workspace with deployment pipelines.
- Add a machine-learning score next to the rules to catch STEALTH-style fraud.
- Switch to dynamic RLS driven by a user-to-state mapping table.
