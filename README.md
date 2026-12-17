# Pre-Dispatch Document Check

Local MVP for checking export railway container documents before dispatch to China. The application compares document values with the shipment record, stores inconsistencies, and blocks dispatch when a critical error remains.

This repository currently contains Step 1 (project skeleton, SQLite schema, Excel import) and Step 2 (the validation engine and the dispatch guard). The Russian user interface is not built yet.

## Constraints

- The interface, when it is added, will be in Russian. Code, database fields, and this README stay in English.
- `data/SIBUR_Dataset.xlsx` is source data. The importer opens it read-only and checks that its SHA-256 does not change.
- After dependencies are installed, the import does not use the network and does not call external APIs.
- Shipment rows are not sent to an external service.

## Setup

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` pins pandas, openpyxl, and Streamlit. Step 1 uses pandas and openpyxl. Streamlit is reserved for the interface in a later step.

## Import

```bash
python -m app.seed
```

The command deletes `data/app.db` if it already exists, creates the schema, and loads every worksheet. A successful run ends with `IMPORT PASSED`.

There is no web screen to open at this step.

## Validation

The validation engine reads the 17 checks from the `rules` table and runs one handler per `rule_id`. No rule or warning condition is invented in code. For every shipment it compares the current documents (`is_current = 1`) with the shipment record:

- Shipment-level checks: `D01` (one current document of each required type) and `V01` (core documents approved in the demo; the SMGS draft may stay a draft).
- Document-level checks: grade, batch, net weight, cargo gross weight, package count, container number, seal number, country of origin, buyer, document date, and the invoice amount. `C03` validates the container number format and its ISO 6346 check digit.
- A document-level check runs only when the document carries the relevant field, so a quality certificate (which has only grade and batch) is not flagged for its empty weights.
- A shipment has no grade column; `G01` compares the document grade with the grade of the shipment's batch.

Run it with:

```bash
python -m app.validation
```

The engine replaces the findings of each processed shipment, writes them to the `findings` table, and sets `shipments.validation_status` to `blocked` when any blocking finding exists, otherwise to `ready`. The run ends with `VALIDATION PASSED` and also self-checks the result against the workbook oracle: the live findings must equal the 14 `dataset_findings` rows, and the statuses must match `dataset_expected` (35 ready, 5 blocked).

The engine does not rebuild `data/app.db`; it only reads the seeded rows and writes the live `findings` rows and the shipment statuses. Run `python -m app.seed` first to create the database.

## Dispatch confirmation

Only the logistics coordinator confirms dispatch. `app.dispatch.confirm_dispatch` refuses to run while a shipment is not `ready` or while it still has blocking findings, and it rejects any other role. A blocked shipment can never be dispatched.

## Authentication

The workbook `users` table has no password column, so it cannot authenticate on its own. The app adds a small credential store in the same local database:

- `app/auth.py` creates a `user_credentials` table with `CREATE TABLE IF NOT EXISTS`. No existing table or column is changed.
- Passwords are hashed with PBKDF2-HMAC-SHA256 and a per-user random salt (standard library only, no external services).
- On first launch the app provisions a demo password `<username>-demo` for every user. Change it with:

```bash
python -m app.auth set-password <username>
```

This is an MVP compromise. The passwords are hashed and salted, but the demo defaults are predictable and documented, so rotate them before any real use. The login screen never lists users or roles, the role is read from the database, and there is no way to select or change it in the interface.

The `users` table also gets an additive `display_name` column (`app/profile.py`), the smallest safe migration. It holds the employee's name shown in the interface; when it is not set the interface shows «Имя не указано». Configure it with:

```bash
python -m app.profile set-name <username> "<Имя>"
```

## Interface (Russian)

The Streamlit interface is entirely in Russian. Launch it after the database exists:

```bash
streamlit run app/ui.py
```

Sections (each with a complete page layout):

1. «Рабочий стол» — role-specific dashboard: a welcome with the employee's display name and role, shipment KPIs, a "Мои задачи" section built from real records, quick actions, and recent activity.
2. «Реестр отправок» — full registry with search, filters (status, route, buyer), sorting, pagination, a clear-filters action, and click-to-open shipment cards.
3. «Документы» — centralized document register with filters, a document detail view (all fields and edit history) and role-based editing.
4. «Проверка документов» — the 17 rules, ready/blocked/findings metrics, the findings table with filters, and a "Проверить все отправки" action for the coordinator.
5. «Подтверждение отправки» — logistics coordinator only; ready shipments require an explicit confirmation, blocked shipments cannot be confirmed.
6. «Аналитика и отчёты» — read-only analytics: statuses, ready share, routes, findings by rule and by responsible role, most problematic shipments, tariffs and storage cost examples.
7. «Профиль» — the employee's name, login and role; the role cannot be changed in the interface.

The sidebar shows the employee's display name and role, the navigation is permission-based, and there is a logout button.

The five roles and the documents they may edit:

| Role | Editable documents |
|---|---|
| Менеджер по продажам (`sales_manager`) | Contract specification, Commercial invoice |
| Лаборатория завода (`plant_laboratory`) | Quality certificate |
| Координатор логистики (`logistics_coordinator`) | Packing list; dispatch confirmation |
| Таможенный брокер (`customs_broker`) | SMGS draft |
| Руководитель ЖД-логистики (`head_of_rail_logistics`) | none (read-only) |

The Certificate of origin stays read-only. An edit is recorded in the `edits` table, then the validation engine recomputes the findings and the shipment status.

## How to verify

1. Run `python -m app.seed`.
2. Confirm the printed row counts:

| Table | Rows |
|---|---|
| products | 5 |
| routes | 3 |
| batches | 40 |
| shipments | 40 |
| documents | 240 |
| rules | 17 |
| dataset_expected | 40 |
| dataset_findings | 14 |
| dataset_corrections | 5 |
| tariffs | 4 |
| cost_examples | 3 |
| sources | 11 |
| users | 5 |
| findings | 0 |
| edits | 0 |

3. Confirm the spot checks for the five known source errors:
   - `DOC-0003-COMMERCIAL_INVOICE` net weight `24500`
   - `DOC-0008-QUALITY_CERTIFICATE` batch `DEMO-B-2027-9999`
   - `DOC-0017-COMMERCIAL_INVOICE` grade `PP H030 GP/1`
   - `DOC-0026-PACKING_LIST` cargo gross weight `22800`
   - `DOC-0035-CONTRACT_SPECIFICATION` net weight `24000`
4. Confirm the line `Excel file unchanged` and a SHA-256. The importer fails if the workbook bytes change.
5. Optional SQL check:

```bash
sqlite3 data/app.db "PRAGMA foreign_key_check; SELECT COUNT(*) FROM documents;"
```

`PRAGMA foreign_key_check` prints nothing when every foreign key holds. The document count is `240`.

`dataset_expected`, `dataset_findings`, and `dataset_corrections` are copies of the workbook oracle. The validation engine writes the live `findings` rows and sets `shipments.validation_status`; `edits` stays empty until document editing exists. `shipments.validation_status` is left `NULL` on import. Allowed values are `ready`, `warning`, and `blocked`. This dataset produces only `ready` and `blocked`.

6. To verify validation, run `python -m app.validation`. It ends with `VALIDATION PASSED`, writes 14 findings, and sets 35 shipments to `ready` and 5 to `blocked`.

## Schema

Application tables:

- `users` — five local demo roles, without passwords.
- `issuer_role_map` — workbook issuer label to application role. `Origin certificate issuer` maps to no role.
- `document_types` — owner role and edit flag. Certificate of origin has `editable = 0`.
- `products`, `routes`, `batches`, `shipments`, `documents` — workbook entities.
- `rules` — the 17 checks, all severity `Block` in the source file.
- `dataset_expected`, `dataset_findings`, `dataset_corrections` — oracle rows for later tests.
- `findings`, `edits` — empty until the application starts writing them.
- `tariffs`, `cost_examples`, `sources` — reference sheets for the later dashboard.
- `user_credentials` — local password store added by `app/auth.py` (PBKDF2-HMAC-SHA256 hashes). Not part of the workbook import.
- `app_meta` — schema version and the workbook hash used for the load.

`documents.is_current` is `1` when the workbook `Version` equals `Current version`. Seeded rows are all version 1 and current.

Weights, package counts, and money amounts in the workbook are whole numbers and are stored as integers. Melt flow rate on products is text because two polypropylene grades use the range `2.5-3.5`. Empty measurement cells, including every weight on a quality certificate, are `NULL`.

The shipment sheet has no origin column. Import sets `shipments.origin_country` to `Russia`, because every plant is in Russia and every filled document origin is `Russia`.

Findings in the workbook name the invoice amount field `invoice_amount_usd_demo`. The document column is `demo_invoice_amount_usd`. The oracle keeps the workbook field name unchanged.

## Decisions recorded for later steps

- Only the logistics coordinator will confirm dispatch. The head of rail logistics is read-only and will use the management dashboard.
- Certificate of origin stays read-only. No extra user role is created.
- The `warning` status exists in the shipment status constraint. No non-blocking rule is added. The current workbook produces only ready and blocked shipments.

## What is not in this step

Shipment creation comes in a later step. The Russian Streamlit screens, document editing, the storage-cost dashboard, the validation engine, and the dispatch guard are all in place.

## Database backends

The application supports two backends through `app/db.py`:

- **PostgreSQL** — used automatically when the `DATABASE_URL` environment variable is set (for example on Render). The `postgres://` scheme is normalised to `postgresql://`.
- **SQLite** — used when `DATABASE_URL` is not set; the local file stays `data/app.db`, so development needs no configuration.

The same SQL runs on both backends. A thin compatibility layer converts `?` placeholders to psycopg2 `%s`, gives result rows both `row["column"]` and `row[0]` access, and mirrors `execute`, `executemany`, `executescript`, `commit`, `rollback` and `with connection:`. All tables, validation rules, roles, permissions, document editing and the dispatch guard are unchanged.

Schema creation is idempotent (`CREATE TABLE IF NOT EXISTS`) and never deletes or recreates records: on startup `app.db.ensure_schema()` only creates tables that are missing. Integer surrogate keys use `SERIAL` on PostgreSQL.

## Local development (SQLite)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed          # one-time: create and fill data/app.db
streamlit run app/ui.py
```

With no `DATABASE_URL`, everything works exactly as before.

## Deploy on Render (PostgreSQL)

1. Create a **PostgreSQL** instance on Render and copy its **Internal Database URL**.
2. Create a **Web Service** from this repository with:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `streamlit run app/ui.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`
3. Add an environment variable `DATABASE_URL` = the PostgreSQL URL from step 1. Keep it secret; the application never prints it.
4. First run only: load the workbook into the empty PostgreSQL database. This is non-destructive — if the database already holds data, the import is skipped:

   ```bash
   python -m app.seed
   ```

   Run it from the Render Shell (or locally with `DATABASE_URL` exported). It creates the schema if needed and inserts the rows once. It never drops tables or deletes existing records.
5. Open the service URL and sign in. Demo passwords are provisioned automatically (`<username>-demo`); rotate them with `python -m app.auth set-password <username>`.

### Render notes

- `.streamlit/config.toml` sets `server.headless = true` for containerised hosting.
- `psycopg2-binary` is included in `requirements.txt` as the PostgreSQL driver.
- Never commit `DATABASE_URL`; set it in the Render dashboard only.
