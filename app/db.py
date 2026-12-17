"""SQLite schema and connections for the local application database."""

from __future__ import annotations

import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
EXCEL_PATH = DATA_DIR / "SIBUR_Dataset.xlsx"
DB_PATH = DATA_DIR / "app.db"

SCHEMA_VERSION = "1"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE users (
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

CREATE TABLE issuer_role_map (
    source_label TEXT PRIMARY KEY,
    role TEXT REFERENCES users (role)
);

CREATE TABLE document_types (
    document_type TEXT PRIMARY KEY,
    owner_role TEXT REFERENCES users (role),
    editable INTEGER NOT NULL CHECK (editable IN (0, 1))
);

CREATE TABLE products (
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

CREATE TABLE routes (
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

CREATE TABLE batches (
    batch_id TEXT PRIMARY KEY,
    batch_number TEXT NOT NULL UNIQUE,
    product_id TEXT NOT NULL REFERENCES products (product_id),
    grade TEXT NOT NULL,
    plant TEXT NOT NULL,
    manufacture_date TEXT,
    quality_status TEXT
);

CREATE TABLE shipments (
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

CREATE TABLE documents (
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

CREATE UNIQUE INDEX ux_documents_current_type
ON documents (shipment_id, document_type)
WHERE is_current = 1;

CREATE TABLE rules (
    rule_id TEXT PRIMARY KEY,
    check_name TEXT NOT NULL,
    logic TEXT NOT NULL,
    severity TEXT NOT NULL
);

CREATE TABLE dataset_expected (
    shipment_id TEXT PRIMARY KEY REFERENCES shipments (shipment_id),
    expected_status TEXT NOT NULL,
    primary_rule_id TEXT REFERENCES rules (rule_id),
    description TEXT NOT NULL
);

CREATE TABLE dataset_findings (
    id INTEGER PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    rule_id TEXT NOT NULL REFERENCES rules (rule_id),
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    expected_value TEXT NOT NULL,
    actual_value TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE dataset_corrections (
    id INTEGER PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments (shipment_id),
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    value_before TEXT NOT NULL,
    value_after TEXT NOT NULL,
    responsible_role TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE findings (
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

CREATE TABLE edits (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents (document_id),
    field_name TEXT NOT NULL,
    value_before TEXT,
    value_after TEXT,
    role TEXT REFERENCES users (role),
    reason TEXT,
    edited_at TEXT NOT NULL
);

CREATE TABLE tariffs (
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

CREATE TABLE cost_examples (
    example_id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    hold_days INTEGER NOT NULL,
    storage_days_before_hold INTEGER NOT NULL,
    included_days INTEGER NOT NULL,
    chargeable_days INTEGER NOT NULL,
    rate_rub_per_day INTEGER NOT NULL,
    additional_storage_cost_rub INTEGER NOT NULL
);

CREATE TABLE sources (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    data_used TEXT,
    url TEXT
);
"""


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA)
    connection.execute(
        "INSERT INTO app_meta (key, value) VALUES (?, ?)",
        ("schema_version", SCHEMA_VERSION),
    )
