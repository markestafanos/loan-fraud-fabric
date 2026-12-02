# Power BI - measures, relationships and row-level security

Semantic model: `sm_loan_fraud` (Direct Lake), built from the **LoanFraudDB** SQL analytics endpoint.

## Tables in the model (tables only - no views, so it stays in Direct Lake mode)

- BUSINESS.FACT_LOAN_APPLICATION
- BUSINESS.DIM_CUSTOMER
- BUSINESS.DIM_DEVICE
- BUSINESS.DIM_CREDIT_PROFILE
- BUSINESS.DIM_DATE
- STAGE.STG_PLANTED_FRAUD (answer key)

## Relationships (Model view)

| From (many) | To (one) | Column | Direction |
|---|---|---|---|
| FACT_LOAN_APPLICATION | DIM_CUSTOMER | CUSTOMER_KEY | Single |
| FACT_LOAN_APPLICATION | DIM_DEVICE | DEVICE_KEY | Single |
| FACT_LOAN_APPLICATION | DIM_CREDIT_PROFILE | CREDIT_KEY | Single |
| FACT_LOAN_APPLICATION | DIM_DATE | DATE_KEY | Single |
| STG_PLANTED_FRAUD | FACT_LOAN_APPLICATION | APPLICATION_ID | Single |

Mark `DIM_DATE` as the date table (date column: `FULL_DATE`).

## Measures (create on FACT_LOAN_APPLICATION)

```DAX
Applications = COUNTROWS ( FACT_LOAN_APPLICATION )

Fraud Cases = CALCULATE ( [Applications], FACT_LOAN_APPLICATION[FRAUD_FLAG] = TRUE () )

Fraud Rate % = DIVIDE ( [Fraud Cases], [Applications] )

Risky Loans = CALCULATE ( [Applications], FACT_LOAN_APPLICATION[CREDIT_RISK_FLAG] = TRUE () )

Amount at Risk = CALCULATE ( SUM ( FACT_LOAN_APPLICATION[REQUESTED_AMOUNT] ), FACT_LOAN_APPLICATION[FRAUD_FLAG] = TRUE () )

P95 Detection (s) = PERCENTILE.INC ( FACT_LOAN_APPLICATION[DETECTION_SECONDS], 0.95 )

Planted Fraud = COUNTROWS ( STG_PLANTED_FRAUD )

Planted Caught = CALCULATE ( COUNTROWS ( STG_PLANTED_FRAUD ), FACT_LOAN_APPLICATION[FRAUD_FLAG] = TRUE () )

Recall % = DIVIDE ( [Planted Caught], [Planted Fraud] )
```

Format `Fraud Rate %` and `Recall %` as Percentage; `Amount at Risk` as Currency.

## Row-level security roles (Manage roles)

| Role | Table | DAX filter |
|---|---|---|
| NSW Risk Team | DIM_CUSTOMER | `[STATE] = "NSW"` |
| VIC Risk Team | DIM_CUSTOMER | `[STATE] = "VIC"` |
| QLD Risk Team | DIM_CUSTOMER | `[STATE] = "QLD"` |

Test with "Test as role" / "View as" - every visual should only show that state.
Note: RLS doesn't apply to workspace Admins/Members/Contributors - test with View as.
