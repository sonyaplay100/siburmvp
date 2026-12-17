"""Database access for the SIBUR MVP.

The application runs on **PostgreSQL** when the ``DATABASE_URL`` environment
variable is set (for example on Render), and on the local **SQLite** file
otherwise, so development keeps working without any configuration.

The same SQL statements are used for both backends. A thin compatibility
layer wraps the PostgreSQL connection so that:

* ``?`` placeholders become ``%s`` (psycopg2 style),
* result rows support both ``row["column"]`` and ``row[0]`` access,
* ``execute``, ``executemany``, ``executescript``, ``commit``, ``rollback``
  and ``with connection:`` behave like the ``sqlite3`` equivalents.

Schema creation is idempotent (``CREATE ... IF NOT EXISTS``) and never deletes
or recreates existing records.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
EXCEL_PATH = DATA_DIR / "SIBUR_Dataset.xlsx"
DB_PATH = DATA_DIR / "app.db"

SCHEMA_VERSION = "1"

# --------------------------------------------------------------------------
# SQLite schema (local development). Idempotent, safe to run repeatedly.
# --------------------------------------------------------------------------

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL UNIQUE CHECK (
        role IN (
            'sales_manager',
            'plant_laboratory',
            'logistics_coordinator',
            'customs_broker',
            'head_of_rail_logistics'
        )
    )
);

CREATE TABLE IF NOT EXISTS issuer_role_map (
    source_label TEXT PRIMARY KEY,
    role TEXT REFERENCES users (role)
);

CREATE TABLE IF NOT EXISTS document_types (
    document_type TEXT PRIMARY KEY,
    owner_role TEXT REFERENCES users (role),
    editable INTEGER NOT NULL CHECK (editable IN (0, 1))
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    grade TEXT NOT NULL,
    polymer_type TEXT NOT NULL,
    plant TEXT NOT NULL,
    plant_city TEXT NOT NULL,
    density_g_cm3 REAL,
    mfr_g_10min TEXT,
    mfr_temperature_c REAL,
    mfr_load_kg REAL,
    shop_price_rub_t INTEGER,
    price_date TEXT,
    source_id TEXT
);

CREATE TABLE IF NOT EXISTS routes (
    route_id TEXT PRIMARY KEY,
    plant_city TEXT,
    departure_station TEXT,
    via TEXT,
    destination_country TEXT,
    destination_city TEXT,
    transport TEXT,
    status TEXT,
    source_ids TEXT
);

CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    batch_number TEXT NOT NULL UNIQUE,
    product_id TEXT NOT NULL REFERENCES products (product_id),
    grade TEXT NOT NULL,
    plant TEXT NOT NULL,
    manufacture_date TEXT,
    quality_status TEXT
);

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products (product_id),
    route_id TEXT NOT NULL REFERENCES routes (route_id),
    buyer TEXT NOT NULL,
    batch_number TEXT NOT NULL REFERENCES batches (batch_number),
    container_number TEXT NOT NULL,
    seal_number TEXT NOT NULL,
    planned_dispatch TEXT NOT NULL,
    bags INTEGER NOT NULL,
    net_weight_per_bag_kg INTEGER NOT NULL,
    net_weight_kg INTEGER NOT NULL,
    packaging_tare_kg INTEGER NOT NULL,
    cargo_gross_weight_kg INTEGER NOT NULL,
    container_tare_kg INTEGER NOT NULL,
    loaded_container_mass_kg INTEGER NOT NULL,
    demo_price_usd_t INTEGER NOT NULL,
    demo_invoice_amount_usd INTEGER NOT NULL,
    origin_country TEXT NOT NULL DEFAULT 'Russia',
    validation_status TEXT CHECK (
        validation_status IS NULL
        OR validation_status IN ('ready', 'warning', 'blocked')
    ),
    dispatch_status TEXT NOT NULL DEFAULT 'in_progress' CHECK (
        dispatch_status IN ('in_progress', 'dispatched')
    ),
    confirmed_by TEXT REFERENCES users (role),
    confirmed_at TEXT,
    created_by TEXT REFERENCES users (role)
);

CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    document_type TEXT NOT NULL REFERENCES document_types (document_type),
    document_number TEXT NOT NULL UNIQUE,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
    issue_date TEXT,
    issuer_role TEXT NOT NULL REFERENCES issuer_role_map (source_label),
    grade TEXT,
    batch_number TEXT,
    net_weight_kg INTEGER,
    cargo_gross_weight_kg INTEGER,
    packaging_tare_kg INTEGER,
    bags INTEGER,
    net_weight_per_bag_kg INTEGER,
    container_number TEXT,
    seal_number TEXT,
    country_of_origin TEXT,
    buyer TEXT,
    currency TEXT,
    demo_price_usd_t INTEGER,
    demo_invoice_amount_usd INTEGER
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_documents_current_type
ON documents (shipment_id, document_type)
WHERE is_current = 1;

CREATE TABLE IF NOT EXISTS rules (
    rule_id TEXT PRIMARY KEY,
    check_name TEXT NOT NULL,
    logic TEXT NOT NULL,
    severity TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_expected (
    shipment_id TEXT PRIMARY KEY REFERENCES shipments (shipment_id),
    expected_status TEXT NOT NULL,
    primary_rule_id TEXT REFERENCES rules (rule_id),
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_findings (
    id INTEGER PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    rule_id TEXT NOT NULL REFERENCES rules (rule_id),
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    expected_value TEXT NOT NULL,
    actual_value TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_corrections (
    id INTEGER PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    value_before TEXT NOT NULL,
    value_after TEXT NOT NULL,
    responsible_role TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    rule_id TEXT NOT NULL REFERENCES rules (rule_id),
    document_id TEXT REFERENCES documents (document_id),
    field_name TEXT,
    expected_value TEXT,
    actual_value TEXT,
    description TEXT NOT NULL,
    severity TEXT NOT NULL,
    responsible_role TEXT,
    detected_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id INTEGER PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    finding_key TEXT NOT NULL,
    finding_id INTEGER,
    document_type TEXT REFERENCES document_types (document_type),
    rule_id TEXT NOT NULL REFERENCES rules (rule_id),
    field_name TEXT,
    expected_value TEXT,
    actual_value TEXT,
    description TEXT NOT NULL,
    responsible_role TEXT REFERENCES users (role),
    status TEXT NOT NULL CHECK (status IN ('open', 'resolved')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_tasks_open_finding
ON tasks (finding_key) WHERE status = 'open';

CREATE TABLE IF NOT EXISTS edits (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    value_before TEXT,
    value_after TEXT,
    role TEXT REFERENCES users (role),
    reason TEXT,
    edited_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tariffs (
    tariff_id TEXT PRIMARY KEY,
    service TEXT NOT NULL,
    container_size TEXT NOT NULL,
    included_storage_days INTEGER NOT NULL,
    rate_rub_per_container_day INTEGER NOT NULL,
    vat_included INTEGER NOT NULL CHECK (vat_included IN (0, 1)),
    reference_file_date TEXT,
    section TEXT,
    page INTEGER,
    source_id TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS cost_examples (
    example_id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    hold_days INTEGER NOT NULL,
    storage_days_before_hold INTEGER NOT NULL,
    included_days INTEGER NOT NULL,
    chargeable_days INTEGER NOT NULL,
    rate_rub_per_day INTEGER NOT NULL,
    additional_storage_cost_rub INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    data_used TEXT,
    url TEXT
);
"""

# --------------------------------------------------------------------------
# PostgreSQL schema. Mirrors the SQLite schema. Idempotent and non-destructive.
# Integer surrogate keys use SERIAL so inserts that omit ``id`` still work.
# --------------------------------------------------------------------------

SCHEMA_PG = """
CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL UNIQUE CHECK (
        role IN (
            'sales_manager',
            'plant_laboratory',
            'logistics_coordinator',
            'customs_broker',
            'head_of_rail_logistics'
        )
    )
);

CREATE TABLE IF NOT EXISTS issuer_role_map (
    source_label TEXT PRIMARY KEY,
    role TEXT REFERENCES users (role)
);

CREATE TABLE IF NOT EXISTS document_types (
    document_type TEXT PRIMARY KEY,
    owner_role TEXT REFERENCES users (role),
    editable INTEGER NOT NULL CHECK (editable IN (0, 1))
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    grade TEXT NOT NULL,
    polymer_type TEXT NOT NULL,
    plant TEXT NOT NULL,
    plant_city TEXT NOT NULL,
    density_g_cm3 REAL,
    mfr_g_10min TEXT,
    mfr_temperature_c REAL,
    mfr_load_kg REAL,
    shop_price_rub_t INTEGER,
    price_date TEXT,
    source_id TEXT
);

CREATE TABLE IF NOT EXISTS routes (
    route_id TEXT PRIMARY KEY,
    plant_city TEXT,
    departure_station TEXT,
    via TEXT,
    destination_country TEXT,
    destination_city TEXT,
    transport TEXT,
    status TEXT,
    source_ids TEXT
);

CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    batch_number TEXT NOT NULL UNIQUE,
    product_id TEXT NOT NULL REFERENCES products (product_id),
    grade TEXT NOT NULL,
    plant TEXT NOT NULL,
    manufacture_date TEXT,
    quality_status TEXT
);

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products (product_id),
    route_id TEXT NOT NULL REFERENCES routes (route_id),
    buyer TEXT NOT NULL,
    batch_number TEXT NOT NULL REFERENCES batches (batch_number),
    container_number TEXT NOT NULL,
    seal_number TEXT NOT NULL,
    planned_dispatch TEXT NOT NULL,
    bags INTEGER NOT NULL,
    net_weight_per_bag_kg INTEGER NOT NULL,
    net_weight_kg INTEGER NOT NULL,
    packaging_tare_kg INTEGER NOT NULL,
    cargo_gross_weight_kg INTEGER NOT NULL,
    container_tare_kg INTEGER NOT NULL,
    loaded_container_mass_kg INTEGER NOT NULL,
    demo_price_usd_t INTEGER NOT NULL,
    demo_invoice_amount_usd INTEGER NOT NULL,
    origin_country TEXT NOT NULL DEFAULT 'Russia',
    validation_status TEXT CHECK (
        validation_status IS NULL
        OR validation_status IN ('ready', 'warning', 'blocked')
    ),
    dispatch_status TEXT NOT NULL DEFAULT 'in_progress' CHECK (
        dispatch_status IN ('in_progress', 'dispatched')
    ),
    confirmed_by TEXT REFERENCES users (role),
    confirmed_at TEXT,
    created_by TEXT REFERENCES users (role)
);

CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    document_type TEXT NOT NULL REFERENCES document_types (document_type),
    document_number TEXT NOT NULL UNIQUE,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
    issue_date TEXT,
    issuer_role TEXT NOT NULL REFERENCES issuer_role_map (source_label),
    grade TEXT,
    batch_number TEXT,
    net_weight_kg INTEGER,
    cargo_gross_weight_kg INTEGER,
    packaging_tare_kg INTEGER,
    bags INTEGER,
    net_weight_per_bag_kg INTEGER,
    container_number TEXT,
    seal_number TEXT,
    country_of_origin TEXT,
    buyer TEXT,
    currency TEXT,
    demo_price_usd_t INTEGER,
    demo_invoice_amount_usd INTEGER
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_documents_current_type
ON documents (shipment_id, document_type)
WHERE is_current = 1;

CREATE TABLE IF NOT EXISTS rules (
    rule_id TEXT PRIMARY KEY,
    check_name TEXT NOT NULL,
    logic TEXT NOT NULL,
    severity TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_expected (
    shipment_id TEXT PRIMARY KEY REFERENCES shipments (shipment_id),
    expected_status TEXT NOT NULL,
    primary_rule_id TEXT REFERENCES rules (rule_id),
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_findings (
    id SERIAL PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    rule_id TEXT NOT NULL REFERENCES rules (rule_id),
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    expected_value TEXT NOT NULL,
    actual_value TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_corrections (
    id SERIAL PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    value_before TEXT NOT NULL,
    value_after TEXT NOT NULL,
    responsible_role TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS findings (
    id SERIAL PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    rule_id TEXT NOT NULL REFERENCES rules (rule_id),
    document_id TEXT REFERENCES documents (document_id),
    field_name TEXT,
    expected_value TEXT,
    actual_value TEXT,
    description TEXT NOT NULL,
    severity TEXT NOT NULL,
    responsible_role TEXT,
    detected_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id SERIAL PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    finding_key TEXT NOT NULL,
    finding_id INTEGER,
    document_type TEXT REFERENCES document_types (document_type),
    rule_id TEXT NOT NULL REFERENCES rules (rule_id),
    field_name TEXT,
    expected_value TEXT,
    actual_value TEXT,
    description TEXT NOT NULL,
    responsible_role TEXT REFERENCES users (role),
    status TEXT NOT NULL CHECK (status IN ('open', 'resolved')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_tasks_open_finding
ON tasks (finding_key) WHERE status = 'open';

CREATE TABLE IF NOT EXISTS edits (
    id SERIAL PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    value_before TEXT,
    value_after TEXT,
    role TEXT REFERENCES users (role),
    reason TEXT,
    edited_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tariffs (
    tariff_id TEXT PRIMARY KEY,
    service TEXT NOT NULL,
    container_size TEXT NOT NULL,
    included_storage_days INTEGER NOT NULL,
    rate_rub_per_container_day INTEGER NOT NULL,
    vat_included INTEGER NOT NULL CHECK (vat_included IN (0, 1)),
    reference_file_date TEXT,
    section TEXT,
    page INTEGER,
    source_id TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS cost_examples (
    example_id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    hold_days INTEGER NOT NULL,
    storage_days_before_hold INTEGER NOT NULL,
    included_days INTEGER NOT NULL,
    chargeable_days INTEGER NOT NULL,
    rate_rub_per_day INTEGER NOT NULL,
    additional_storage_cost_rub INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    data_used TEXT,
    url TEXT
);
"""


# --------------------------------------------------------------------------
# Backend selection
# --------------------------------------------------------------------------

def database_url() -> str | None:
    """Return the configured PostgreSQL URL, or ``None`` for SQLite.

    Credentials are never logged or returned to the interface.
    """
    url = os.environ.get("DATABASE_URL")
    if not url:
        return None
    url = url.strip()
    if not url:
        return None
    # Render historically hands out ``postgres://``; psycopg2 expects
    # ``postgresql://``. Normalise the scheme without touching credentials.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def using_postgres() -> bool:
    return database_url() is not None


def is_postgres(connection: object) -> bool:
    return isinstance(connection, PostgresConnection)


def lock_shipment(connection, shipment_id: str) -> None:
    """Serialize shipment validation and dispatch for one shipment."""
    if is_postgres(connection):
        connection.execute(
            "SELECT shipment_id FROM shipments WHERE shipment_id = ? FOR UPDATE",
            (shipment_id,),
        ).fetchone()
        return

    connection.execute(
        "UPDATE shipments SET validation_status = validation_status WHERE shipment_id = ?",
        (shipment_id,),
    )


# --------------------------------------------------------------------------
# Row that mimics sqlite3.Row (name and position access)
# --------------------------------------------------------------------------

class Row:
    """Row supporting both ``row["column"]`` and ``row[0]`` access."""

    __slots__ = ("_keys", "_values", "_index")

    def __init__(self, keys, values):
        self._keys = list(keys)
        self._values = tuple(values)
        self._index = {key: position for position, key in enumerate(self._keys)}

    def __getitem__(self, key):
        if isinstance(key, (int, slice)):
            return self._values[key]
        return self._values[self._index[key]]

    def keys(self):
        return list(self._keys)

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def __contains__(self, key):
        return key in self._index

    def get(self, key, default=None):
        position = self._index.get(key)
        return self._values[position] if position is not None else default

    def __repr__(self):
        return f"Row({dict(zip(self._keys, self._values))!r})"


# --------------------------------------------------------------------------
# PostgreSQL compatibility layer (psycopg2)
# --------------------------------------------------------------------------

def _translate_placeholders(sql: str) -> str:
    """Convert ``?`` placeholders to psycopg2 ``%s`` placeholders."""
    return sql.replace("?", "%s")


def _split_statements(script: str) -> list[str]:
    """Split a multi-statement SQL script into individual statements."""
    return [statement.strip() for statement in script.split(";") if statement.strip()]


class PostgresCursor:
    """Buffered result wrapper returning :class:`Row` objects."""

    def __init__(self, keys, values, rowcount: int):
        self._keys = list(keys)
        self._values = list(values)
        self._position = 0
        self._rowcount = rowcount

    def _wrap(self, values):
        return None if values is None else Row(self._keys, values)

    def fetchone(self):
        if self._position >= len(self._values):
            return None
        values = self._values[self._position]
        self._position += 1
        return self._wrap(values)

    def fetchall(self):
        values = self._values[self._position:]
        self._position = len(self._values)
        return [self._wrap(row) for row in values]

    def __iter__(self):
        return iter(self.fetchall())

    @property
    def rowcount(self):
        return self._rowcount


class PostgresConnection:
    """Connection wrapper giving psycopg2 the ``sqlite3``-like API we use."""

    def __init__(self, raw):
        self._raw = raw

    def execute(self, sql: str, params: tuple = ()):
        cursor = self._raw.cursor()
        try:
            cursor.execute(_translate_placeholders(sql), params)
            description = cursor.description
            keys = [column[0] for column in description] if description else []
            values = cursor.fetchall() if description else []
            return PostgresCursor(keys, values, cursor.rowcount)
        finally:
            cursor.close()

    def executemany(self, sql: str, seq_of_params):
        cursor = self._raw.cursor()
        try:
            cursor.executemany(_translate_placeholders(sql), seq_of_params)
            return PostgresCursor([], [], cursor.rowcount)
        finally:
            cursor.close()

    def executescript(self, script: str) -> None:
        cursor = self._raw.cursor()
        try:
            for statement in _split_statements(script):
                cursor.execute(statement)
        finally:
            cursor.close()

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is None:
            self._raw.commit()
        else:
            self._raw.rollback()
        return False


def _connect_postgres(url: str) -> PostgresConnection:
    try:
        import psycopg2
    except ImportError as error:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "DATABASE_URL is set but psycopg2 is not installed. "
            "Install the PostgreSQL driver with: pip install psycopg2-binary"
        ) from error
    return PostgresConnection(psycopg2.connect(url))


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def connect(db_path: Path | None = None):
    """Open a database connection.

    Uses PostgreSQL when ``DATABASE_URL`` is set, otherwise the local SQLite
    file (``data/app.db`` by default).
    """
    url = database_url()
    if url is not None:
        return _connect_postgres(url)

    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def ensure_schema(connection) -> None:
    """Create missing tables without deleting or recreating any data."""
    if is_postgres(connection):
        connection.executescript(SCHEMA_PG)
        connection.commit()
    else:
        connection.executescript(SCHEMA)


def initialize(connection) -> None:
    """Create the schema. Kept for ``app.seed``; idempotent for both backends."""
    ensure_schema(connection)


def table_columns(connection, table: str) -> list[str]:
    """Return the column names of ``table`` for either backend."""
    if is_postgres(connection):
        rows = connection.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = ? ORDER BY ordinal_position",
            (table,),
        ).fetchall()
        return [row["column_name"] for row in rows]
    return [row["name"] for row in connection.execute(f"PRAGMA table_info({table})")]
