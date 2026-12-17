# SIBUR Rail Logistics

Python and Streamlit application for managing export rail-container shipments and checking their documents before dispatch to China. The application includes a Russian-language interface for shipment and document registries, shipment details, validation, dispatch confirmation, analytics, and employee profile settings.

The validation engine compares current document values with shipment and batch data, stores findings, and blocks dispatch while blocking findings remain. The application supports local SQLite and PostgreSQL through `DATABASE_URL`.

## Constraints

- The Streamlit interface is in Russian. Source code, database fields, and this README are in English.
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

`requirements.txt` pins pandas and openpyxl for workbook import, Streamlit for the current interface, Pillow for profile-image validation, and psycopg2-binary for PostgreSQL.

## Import

> **Warning — local SQLite:** `python -m app.seed` deletes and recreates `data/app.db` before importing the workbook. Use it once to initialize a fresh local database only. Never run it against an existing local database containing user changes; it is not an update or migration command. If the database contains anything you need, keep it and do not run this command.

For a fresh local SQLite setup, first make sure `DATABASE_URL` is unset so the command cannot target PostgreSQL:

```bash
python -m app.seed
```

The command creates the schema and loads every worksheet after rebuilding the local SQLite file. A successful run ends with `IMPORT PASSED`. The application does not import the workbook automatically when it starts.

## Validation

The validation engine reads the 17 checks from the `rules` table and runs one handler per `rule_id`. No rule or warning condition is invented in code. For every shipment it compares the current documents (`is_current = 1`) with the shipment record:

- Shipment-level checks: `D01` (one current document of each required type) and `V01` (core documents approved in the demo; the SMGS draft may stay a draft).
- Document-level checks: grade, batch, net weight, cargo gross weight, package count, container number, seal number, country of origin, buyer, document date, and the invoice amount. `C03` validates the container number format and its ISO 6346 check digit.
- A document-level check runs only when the document carries the relevant field, so a quality certificate (which has only grade and batch) is not flagged for its empty weights.
- A shipment has no grade column; `G01` compares the document grade with the grade of the shipment's batch.

`python -m app.validation` is a write operation: it replaces live findings for processed shipments and updates shipment validation statuses. Run it on a fresh or disposable test database, not as a routine command against a database containing user work.

Run it with:

```bash
python -m app.validation
```

The engine does not rebuild the database. It reads the imported rows, replaces live findings for processed shipments, and sets their `shipments.validation_status` to `blocked` when blocking findings remain, otherwise to `ready`. The run ends with `VALIDATION PASSED` and self-checks the result against the workbook oracle: live findings must equal the 14 `dataset_findings` rows, and statuses must match `dataset_expected` (35 ready, 5 blocked). A fresh database must be initialized from the workbook before validation.

## Dispatch confirmation

Only the logistics coordinator confirms dispatch. `app.dispatch.confirm_dispatch` refuses to run while a shipment is not `ready` or while it still has blocking findings, and it rejects any other role. A blocked shipment can never be dispatched.

## Authentication

The workbook `users` table has no password column, so it cannot authenticate on its own. The app adds a credential store in the configured application database (SQLite locally or PostgreSQL when `DATABASE_URL` is set):

- `app/auth.py` creates a `user_credentials` table with `CREATE TABLE IF NOT EXISTS`. No existing table or column is changed.
- Passwords are hashed with PBKDF2-HMAC-SHA256 and a per-user random salt (standard library only, no external services).
- On first launch the app provisions a demo password `<username>-demo` for every user. Change it with:

```bash
python -m app.auth set-password <username>
```

This is an MVP compromise. The passwords are hashed and salted, but the demo defaults are predictable and documented, so rotate them before any real use. The login screen never lists users or roles, the role is read from the database, and there is no way to select or change it in the interface.

The `users` table also gets an additive `display_name` column (`app/profile.py`) at startup. It holds the employee name shown in the interface; when it is not set the interface shows «Имя не указано». Employees can update their own name from «Профиль». An administrative CLI is also available:

```bash
python -m app.profile set-name <username> "<Имя>"
```

## Application interface (Russian)

The Streamlit application is implemented in `app/ui.py`. After the database has been initialized, start it with:

```bash
streamlit run app/ui.py
```

The sidebar navigation is permission-based. Available sections are:

1. «Рабочий стол» — role-aware dashboard with shipment summaries, tasks, quick actions, and recent activity.
2. «Реестр отправок» — searchable, filterable, sortable, paginated registry; selecting a shipment opens its details.
3. «Документы» — searchable, filterable, sortable, paginated document registry. Selecting a row opens a modal with document details, original document status, automated validation results, findings, and edit history. Existing role-authorized document edits are available in the modal.
4. «Проверка документов» — stored validation rules and findings, status summaries, filters, and a coordinator action to revalidate shipments.
5. «Задачи» — automatically synchronized with validation findings; employees see tasks assigned to their role, while the head of rail logistics has a read-only overall dashboard. Status, responsible-role, and document-type filters are available. Findings for document types with no configured owner remain unassigned and are visible in the overall dashboard; no role is invented.
6. «Подтверждение отправки» — available only to the logistics coordinator. Confirmation requires a ready shipment with no blocking findings.
7. «Аналитика и отчёты» — read-only shipment, route, finding, tariff, and storage-cost analytics.
8. «Профиль» — employee photo, editable display name, read-only login and role, password change, and role-based capabilities. Profile photos are stored locally during SQLite development; on Render they require a configured Persistent Disk (see Render notes).

The sidebar shows the employee's display name and role, the navigation is permission-based, and there is a logout button.

The five roles and their current document-editing and additional permissions:

| Role | Editable documents | Other role-specific access |
|---|---|---|
| Менеджер по продажам (`sales_manager`) | Contract specification, Commercial invoice | — |
| Лаборатория завода (`plant_laboratory`) | Quality certificate | — |
| Координатор логистики (`logistics_coordinator`) | Packing list | Dispatch confirmation; run validation; analytics |
| Таможенный брокер (`customs_broker`) | SMGS draft | — |
| Руководитель ЖД-логистики (`head_of_rail_logistics`) | none (read-only) | Analytics |

The Certificate of origin stays read-only. A permitted document edit is recorded in `edits`; the document is then revalidated and the shipment status is updated.

## Verify the imported dataset and validation

These checks use a disposable, freshly initialized database. If `data/app.db` already contains user or application changes, do not run the seed or validation commands against it. The seed command is destructive for local SQLite; see the warning in [Import](#import).

1. On a fresh local SQLite database only, initialize the workbook data once using the command in the Import section. Ensure `DATABASE_URL` is unset.
2. Confirm the import reports these row counts:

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
| tasks | 0 |
| edits | 0 |

3. Confirm the spot checks for the five known source errors:
   - `DOC-0003-COMMERCIAL_INVOICE` net weight `24500`
   - `DOC-0008-QUALITY_CERTIFICATE` batch `DEMO-B-2027-9999`
   - `DOC-0017-COMMERCIAL_INVOICE` grade `PP H030 GP/1`
   - `DOC-0026-PACKING_LIST` cargo gross weight `22800`
   - `DOC-0035-CONTRACT_SPECIFICATION` net weight `24000`
4. Confirm the line `Excel file unchanged` and a SHA-256. The importer fails if the workbook bytes change.
5. Optional read-only SQL check for a local SQLite database:

```bash
sqlite3 data/app.db "PRAGMA foreign_key_check; SELECT COUNT(*) FROM documents;"
```

`PRAGMA foreign_key_check` prints nothing when every foreign key holds. The document count is `240`. This command is for SQLite; it does not inspect a PostgreSQL database.

`dataset_expected`, `dataset_findings`, and `dataset_corrections` are imported workbook-oracle tables used to verify validation. The live `findings` table is populated by validation, and `shipments.validation_status` is initially `NULL` after import. Authorized document edits are recorded in `edits`; both tables can contain data after application use. Allowed shipment validation statuses are `ready`, `warning`, and `blocked`. This dataset produces only `ready` and `blocked`.

6. To verify validation on this disposable database, run `python -m app.validation`. It ends with `VALIDATION PASSED`, writes 14 findings, and sets 35 shipments to `ready` and 5 to `blocked`. Do not run it against an existing database containing user work; it replaces findings and updates shipment statuses.

## Schema

Application tables:

- `users` — five local demo roles, without passwords.
- `issuer_role_map` — workbook issuer label to application role. `Origin certificate issuer` maps to no role.
- `document_types` — owner role and edit flag. Certificate of origin has `editable = 0`.
- `products`, `routes`, `batches`, `shipments`, `documents` — workbook entities.
- `rules` — the 17 checks, all severity `Block` in the source file.
- `dataset_expected`, `dataset_findings`, `dataset_corrections` — imported workbook oracle rows used by validation checks.
- `findings` — live validation findings, replaced when processed shipments are revalidated.
- `tasks` — additive task history linked to findings by a stable identifier. Revalidation updates unresolved tasks, resolves tasks when findings disappear, and creates a new history row if a finding later returns. Existing live findings are backfilled at application startup. Tasks do not change validation or dispatch status.
- `edits` — audit history for permitted document edits.
- `tariffs`, `cost_examples`, `sources` — reference data used by the analytics page.
- `user_credentials` — credential store added by `app/auth.py` (PBKDF2-HMAC-SHA256 hashes and per-user salts). Not part of the workbook import.
- `app_meta` — schema version and the workbook hash used for the load.
- `users.display_name` — additive profile column created on startup when absent. Profile photos are files, not database columns or rows.

`documents.is_current` is `1` when the workbook `Version` equals `Current version`. Seeded rows are all version 1 and current.

Weights, package counts, and money amounts in the workbook are whole numbers and are stored as integers. Melt flow rate on products is text because two polypropylene grades use the range `2.5-3.5`. Empty measurement cells, including every weight on a quality certificate, are `NULL`.

The shipment sheet has no origin column. Import sets `shipments.origin_country` to `Russia`, because every plant is in Russia and every filled document origin is `Russia`.

Findings in the workbook name the invoice amount field `invoice_amount_usd_demo`. The document column is `demo_invoice_amount_usd`. The oracle keeps the workbook field name unchanged.

## Current implementation boundaries

- Only the logistics coordinator can confirm dispatch. The head of rail logistics is read-only and has access to analytics.
- Task resolution follows successful validation only; tasks never override blocking findings or dispatch restrictions.
- Tariff tables contain published rates and illustrative cost examples, but shipment-specific storage/hold durations and reliable tariff applicability are unavailable. The application does not calculate or display delay-cost estimates.
- Certificate of origin stays read-only. No extra user role is created.
- The `warning` status exists in the shipment status constraint, but no non-blocking rule is configured. The current workbook produces only ready and blocked shipments.
- Shipment creation is not provided by the current application; shipments are loaded from the workbook.

## Database backends

The application supports two backends through `app/db.py`:

- **PostgreSQL** — used automatically when the `DATABASE_URL` environment variable is set (for example on Render). The `postgres://` scheme is normalised to `postgresql://`.
- **SQLite** — used when `DATABASE_URL` is not set; the local file stays `data/app.db`, so development needs no configuration.

The same SQL runs on both backends. A thin compatibility layer converts `?` placeholders to psycopg2 `%s`, gives result rows both `row["column"]` and `row[0]` access, and mirrors `execute`, `executemany`, `executescript`, `commit`, `rollback` and `with connection:`. All tables, validation rules, roles, permissions, document editing and the dispatch guard are unchanged.

Schema creation is idempotent (`CREATE TABLE IF NOT EXISTS`) and never deletes or recreates records: on startup `app.db.ensure_schema()` only creates missing tables. The authentication and profile startup helpers add their credential table and `users.display_name` column when needed. This is separate from `app.seed`, which deletes and rebuilds the local SQLite database. Integer surrogate keys use `SERIAL` on PostgreSQL.

## Local development (SQLite)

When `DATABASE_URL` is unset, the application uses the local `data/app.db` file. If `DATABASE_URL` is set, it connects to PostgreSQL instead.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app/ui.py
```

This starts the application against the existing local `data/app.db`. If the database has not been initialized yet, follow the one-time fresh-database instructions in [Import](#import) first. Do not run `python -m app.seed` to refresh or repair an existing database; it deletes the local SQLite file and all user changes in it.

## Deploy on Render (PostgreSQL)

1. Create a **PostgreSQL** instance on Render and copy its **Internal Database URL**.
2. Create a **Web Service** from this repository with:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `streamlit run app/ui.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`
3. Add an environment variable `DATABASE_URL` = the PostgreSQL URL from step 1. Keep it secret; the application never prints it.
4. Only for a newly created, empty PostgreSQL database, initialize it from the workbook once:

   ```bash
   python -m app.seed
   ```

   Run it from the Render Shell or locally with `DATABASE_URL` deliberately set to that new database. Do not run it against a PostgreSQL database that already contains application data or user changes. The importer skips a PostgreSQL import when the `users` table already contains rows, but that safeguard is not a substitute for checking the target database.
5. Open the service URL and sign in. Demo passwords are provisioned automatically (`<username>-demo`); rotate them with `python -m app.auth set-password <username>`.

### Render notes

- `.streamlit/config.toml` sets `server.headless = true` for containerised hosting.
- Profile photos use Render Persistent Disk storage, not the ephemeral service filesystem. Persistent disks require a paid web service. Attach a disk to the web service with mount path `/var/data/profile_photos` and set `PROFILE_PHOTOS_DIR=/var/data/profile_photos` in the service environment. The app verifies that this configured path is a mount point before reading or writing photos.
- Render triggers a deploy when a persistent disk is attached. Configure the disk and environment variable manually in the Render Dashboard and schedule that deploy as appropriate; no infrastructure changes or deployment are performed by the application code.
- Locally, when `DATABASE_URL` is unset, profile photos are stored in `data/profile_photos/`; this directory is excluded from Git.
- Profile photos are limited to JPG/JPEG/PNG files up to 2 MB. `server.maxUploadSize` enforces the upload limit before the app validates the file contents.
- `psycopg2-binary` is included in `requirements.txt` as the PostgreSQL driver.
- Never commit `DATABASE_URL`; set it in the Render dashboard only.
