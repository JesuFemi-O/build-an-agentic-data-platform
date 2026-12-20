# Warehouse

## What lives here

SQL that sets up MotherDuck access: shares and grants. It is role-based access control (RBAC) as code, so a pull request reviews every change.

## How it is organised

- One SQL file per concern, for example the `marts_share` share and the grant to the reader account.
- `raw` and `analytics` are separate databases. A share exposes only `marts` from `analytics` ([ADR 0010](../docs/decisions/warehouse/0010-raw-and-analytics-databases.md)).
- Each identity gets least privilege ([ADR 0011](../docs/decisions/access/0011-least-privilege-service-accounts-and-shares.md)).
- Location data stays at city level ([ADR 0012](../docs/decisions/access/0012-city-level-location-only.md)).

Only an explicit prod task runs this SQL against MotherDuck.

## Where to start

Read section 8 of [the plan](../docs/00-plan.md#8-access-control-rbac). Then read ADR 0011.
