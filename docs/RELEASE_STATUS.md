# Consolidated integration release status

This archive implements the commercial integration paths in addition to the tested catalog foundation. It is not a fully certified or deployed production product. The previous prototype status remains historical; this file supersedes it for added functionality. Code and fixture checks are different from external-service validation.

| Area | Implemented here | Remaining verification / gaps |
|---|---|---|
| AI | Complete fact selection and single-fact rewriting, independent reviewer, bounded repair, output cap, factual guards, PDF | Real model calls, blind human quality, stronger typed canonical facts/multi-fact authoring, dollar budgets |
| PostgreSQL and auth | Optional psycopg adapter, additive schemas, serial transactions, email code/reset, rate limits, secure cookies | PostgreSQL integration not executed here, no Supabase managed auth/RLS/object storage, verification/reset SMTP live test, SQLite migration not supplied |
| Stripe | Server-fixed $15 payment session, pending order idempotency, signed webhooks, amount/currency checks, one entitlement, refund/dispute pause | Stripe test-mode network tests, tax, out-of-order and partial refund reconciliation, reviewed legal policies, purchase renewal/shortfall workflows |
| Sprint | 15 elapsed days, daily cumulative release, autonomous worker, durable tasks, ledger and replacement cap, optional SMTP digest | Full real 15-day run, notification opt-out/pause UI, provider deliverability and cost tuning |
| Discovery | Approved adapters, dedup, freshness and page reachability, ranked supply check | Commercial permissions, actual network coverage, robust live application validation, semantic evaluation |
| Security/deployment | Container/Compose/CI scaffolding, private artifact volume, secure production config guard, basic hardening | Docker/PG execution, formal audit, isolated parsers, TLS/backup/monitoring, staging deployment, live acceptance |

See PRODUCTION_RUNBOOK.md for the exact external steps, caveats and launch gates. UI branding, logo and CSS unchanged; only necessary flow controls added. No live credentials or private user data included.
