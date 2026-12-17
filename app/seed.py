"""Load data/SIBUR_Dataset.xlsx into the local SQLite database.

The workbook is opened read-only. Re-running this module deletes data/app.db
and builds it again. It does not start the user interface.
"""

from __future__ import annotations

import hashlib
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from app.db import DB_PATH, EXCEL_PATH, connect, ensure_schema, using_postgres

EXPECTED_COUNTS = {
    "products": 5,
    "routes": 3,
    "batches": 40,
    "shipments": 40,
    "documents": 240,
    "rules": 17,
    "dataset_expected": 40,
    "dataset_findings": 14,
    "dataset_corrections": 5,
    "tariffs": 4,
    "cost_examples": 3,
    "sources": 11,
    "users": 5,
    "document_types": 6,
    "issuer_role_map": 5,
    "findings": 0,
    "tasks": 0,
    "edits": 0,
}

USERS = [
    ("sales_manager", "Sales Manager", "sales_manager"),
    ("plant_laboratory", "Plant Laboratory", "plant_laboratory"),
    ("logistics_coordinator", "Logistics Coordinator", "logistics_coordinator"),
    ("customs_broker", "Customs Broker", "customs_broker"),
    ("head_of_rail_logistics", "Head of Rail Logistics", "head_of_rail_logistics"),
]

# Excel issuer labels. Certificate of origin has no application role and is not editable.
ISSUER_ROLE_MAP = [
    ("Export sales", "sales_manager"),
    ("Plant laboratory", "plant_laboratory"),
    ("Logistics coordinator", "logistics_coordinator"),
    ("Customs broker", "customs_broker"),
    ("Origin certificate issuer", None),
]

DOCUMENT_TYPES = [
    ("Contract specification", "sales_manager", 1),
    ("Commercial invoice", "sales_manager", 1),
    ("Packing list", "logistics_coordinator", 1),
    ("Quality certificate", "plant_laboratory", 1),
    ("Certificate of origin", None, 0),
    ("SMGS draft", "customs_broker", 1),
]

PRODUCT_COLUMNS = {
    "Product ID": "product_id",
    "Grade": "grade",
    "Polymer type": "polymer_type",
    "Plant": "plant",
    "Plant city": "plant_city",
    "Density (g/cm3)": "density_g_cm3",
    "MFR (g/10 min)": "mfr_g_10min",
    "MFR temperature (C)": "mfr_temperature_c",
    "MFR load (kg)": "mfr_load_kg",
    "Russia shop price (RUB/t, incl. VAT)": "shop_price_rub_t",
    "Price date": "price_date",
    "Source": "source_id",
}

ROUTE_COLUMNS = {
    "Route ID": "route_id",
    "Plant city": "plant_city",
    "Departure station": "departure_station",
    "Via": "via",
    "Destination country": "destination_country",
    "Destination city": "destination_city",
    "Transport": "transport",
    "Status": "status",
    "Source": "source_ids",
}

BATCH_COLUMNS = {
    "Batch ID": "batch_id",
    "Batch number": "batch_number",
    "Product ID": "product_id",
    "Grade": "grade",
    "Plant": "plant",
    "Manufacture date": "manufacture_date",
    "Quality status": "quality_status",
}

SHIPMENT_COLUMNS = {
    "Shipment ID": "shipment_id",
    "Product ID": "product_id",
    "Route ID": "route_id",
    "Buyer": "buyer",
    "Batch number": "batch_number",
    "Container number": "container_number",
    "Seal number": "seal_number",
    "Planned dispatch": "planned_dispatch",
    "Bags": "bags",
    "Net weight per bag (kg)": "net_weight_per_bag_kg",
    "Net weight (kg)": "net_weight_kg",
    "Packaging tare (kg)": "packaging_tare_kg",
    "Cargo gross weight (kg)": "cargo_gross_weight_kg",
    "Container tare (kg)": "container_tare_kg",
    "Loaded container mass (kg)": "loaded_container_mass_kg",
    "Demo price (USD/t)": "demo_price_usd_t",
    "Demo invoice amount (USD)": "demo_invoice_amount_usd",
}

DOCUMENT_COLUMNS = {
    "Document ID": "document_id",
    "Shipment ID": "shipment_id",
    "Document type": "document_type",
    "Document number": "document_number",
    "Version": "version",
    "Status": "status",
    "Current version": "current_version",
    "Issue date": "issue_date",
    "Issuer role": "issuer_role",
    "Grade": "grade",
    "Batch number": "batch_number",
    "Net weight (kg)": "net_weight_kg",
    "Cargo gross weight (kg)": "cargo_gross_weight_kg",
    "Packaging tare (kg)": "packaging_tare_kg",
    "Bags": "bags",
    "Net weight per bag (kg)": "net_weight_per_bag_kg",
    "Container number": "container_number",
    "Seal number": "seal_number",
    "Country of origin": "country_of_origin",
    "Buyer": "buyer",
    "Currency": "currency",
    "Demo price (USD/t)": "demo_price_usd_t",
    "Demo invoice amount (USD)": "demo_invoice_amount_usd",
}

RULE_COLUMNS = {
    "Rule ID": "rule_id",
    "Check": "check_name",
    "Logic": "logic",
    "Severity": "severity",
}

EXPECTED_COLUMNS = {
    "Shipment ID": "shipment_id",
    "Expected status": "expected_status",
    "Primary rule": "primary_rule_id",
    "Description": "description",
}

FINDING_COLUMNS = {
    "Shipment ID": "shipment_id",
    "Rule ID": "rule_id",
    "Document ID": "document_id",
    "Field": "field_name",
    "Expected value": "expected_value",
    "Actual value": "actual_value",
    "Description": "description",
}

CORRECTION_COLUMNS = {
    "Shipment ID": "shipment_id",
    "Document ID": "document_id",
    "Field": "field_name",
    "Before": "value_before",
    "After": "value_after",
    "Responsible role": "responsible_role",
    "Reason": "reason",
}

TARIFF_COLUMNS = {
    "Tariff ID": "tariff_id",
    "Service": "service",
    "Container size": "container_size",
    "Included storage days": "included_storage_days",
    "Rate (RUB/container/day)": "rate_rub_per_container_day",
    "VAT included": "vat_included",
    "Reference file date": "reference_file_date",
    "Section": "section",
    "Page": "page",
    "Source": "source_id",
    "Note": "note",
}

COST_COLUMNS = {
    "Example ID": "example_id",
    "Description": "description",
    "Hold days": "hold_days",
    "Storage days before hold": "storage_days_before_hold",
    "Included days": "included_days",
    "Chargeable days": "chargeable_days",
    "Rate (RUB/day)": "rate_rub_per_day",
    "Additional storage cost (RUB)": "additional_storage_cost_rub",
}

SOURCE_COLUMNS = {
    "ID": "source_id",
    "Source": "source_name",
    "Data used": "data_used",
    "URL": "url",
}

def file_fingerprint(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest(), path.stat().st_size


def is_blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def as_text(value: object) -> str | None:
    if is_blank(value):
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return format(value, "g")
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def as_int(value: object, column: str) -> int | None:
    if is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{column} is not an integer: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"{column} is not a whole number: {value!r}")
        return int(value)
    text = str(value).strip()
    number = float(text)
    if not number.is_integer():
        raise ValueError(f"{column} is not a whole number: {value!r}")
    return int(number)


def as_bool(value: object, column: str) -> int:
    if isinstance(value, bool):
        return 1 if value else 0
    raise ValueError(f"{column} is not a boolean: {value!r}")


def as_real(value: object, column: str) -> float | None:
    if is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{column} is not a number: {value!r}")
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except ValueError as error:
        raise ValueError(f"{column} is not a number: {value!r}") from error


def as_date(value: object, column: str) -> str | None:
    text = as_text(value)
    if text is None:
        return None
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    raise ValueError(f"{column} is not an ISO date: {value!r}")


def load_sheet(sheet_name: str) -> pd.DataFrame:
    if not EXCEL_PATH.is_file():
        raise FileNotFoundError(f"Workbook not found: {EXCEL_PATH}")
    preview = pd.read_excel(
        EXCEL_PATH,
        sheet_name=sheet_name,
        header=None,
        nrows=1,
        engine="openpyxl",
    )
    first = "" if preview.empty else as_text(preview.iloc[0, 0]) or ""
    header_row = 1 if first == "Invented data" else 0
    frame = pd.read_excel(
        EXCEL_PATH,
        sheet_name=sheet_name,
        header=header_row,
        engine="openpyxl",
    )
    frame = frame.loc[:, ~frame.columns.astype(str).str.startswith("Unnamed")]
    frame = frame.dropna(how="all")
    return frame


def rename_columns(frame: pd.DataFrame, mapping: dict[str, str], sheet_name: str) -> pd.DataFrame:
    missing = [name for name in mapping if name not in frame.columns]
    if missing:
        found = ", ".join(str(column) for column in frame.columns)
        raise ValueError(f"{sheet_name} is missing columns {missing}. Found: {found}")
    extra = [str(column) for column in frame.columns if column not in mapping]
    if extra:
        raise ValueError(f"{sheet_name} has unexpected columns: {extra}")
    return frame.rename(columns=mapping).loc[:, list(mapping.values())]


def insert_rows(
    connection: sqlite3.Connection,
    table: str,
    columns: list[str],
    rows: list[tuple[object, ...]],
) -> None:
    placeholders = ", ".join("?" for _ in columns)
    column_list = ", ".join(columns)
    connection.executemany(
        f"INSERT INTO {table} ({column_list}) VALUES ({placeholders})",
        rows,
    )


def records(frame: pd.DataFrame) -> list[dict[str, object]]:
    return frame.to_dict(orient="records")


def load_reference_data(connection: sqlite3.Connection) -> None:
    insert_rows(
        connection,
        "users",
        ["username", "full_name", "role"],
        list(USERS),
    )
    insert_rows(
        connection,
        "issuer_role_map",
        ["source_label", "role"],
        list(ISSUER_ROLE_MAP),
    )
    insert_rows(
        connection,
        "document_types",
        ["document_type", "owner_role", "editable"],
        list(DOCUMENT_TYPES),
    )


def load_products(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Products"), PRODUCT_COLUMNS, "Products")
    rows = []
    for record in records(frame):
        rows.append(
            (
                as_text(record["product_id"]),
                as_text(record["grade"]),
                as_text(record["polymer_type"]),
                as_text(record["plant"]),
                as_text(record["plant_city"]),
                as_real(record["density_g_cm3"], "density_g_cm3"),
                as_text(record["mfr_g_10min"]),
                as_real(record["mfr_temperature_c"], "mfr_temperature_c"),
                as_real(record["mfr_load_kg"], "mfr_load_kg"),
                as_int(record["shop_price_rub_t"], "shop_price_rub_t"),
                as_date(record["price_date"], "price_date"),
                as_text(record["source_id"]),
            )
        )
    insert_rows(
        connection,
        "products",
        list(PRODUCT_COLUMNS.values()),
        rows,
    )


def load_routes(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Routes"), ROUTE_COLUMNS, "Routes")
    rows = [
        tuple(as_text(record[column]) for column in ROUTE_COLUMNS.values())
        for record in records(frame)
    ]
    insert_rows(connection, "routes", list(ROUTE_COLUMNS.values()), rows)


def load_batches(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Batches"), BATCH_COLUMNS, "Batches")
    rows = []
    for record in records(frame):
        rows.append(
            (
                as_text(record["batch_id"]),
                as_text(record["batch_number"]),
                as_text(record["product_id"]),
                as_text(record["grade"]),
                as_text(record["plant"]),
                as_date(record["manufacture_date"], "manufacture_date"),
                as_text(record["quality_status"]),
            )
        )
    insert_rows(connection, "batches", list(BATCH_COLUMNS.values()), rows)


def load_shipments(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Shipments"), SHIPMENT_COLUMNS, "Shipments")
    columns = [
        *SHIPMENT_COLUMNS.values(),
        "origin_country",
        "validation_status",
        "dispatch_status",
    ]
    rows = []
    for record in records(frame):
        values: list[object] = []
        for column in SHIPMENT_COLUMNS.values():
            if column in {
                "bags",
                "net_weight_per_bag_kg",
                "net_weight_kg",
                "packaging_tare_kg",
                "cargo_gross_weight_kg",
                "container_tare_kg",
                "loaded_container_mass_kg",
                "demo_price_usd_t",
                "demo_invoice_amount_usd",
            }:
                values.append(as_int(record[column], column))
            elif column == "planned_dispatch":
                values.append(as_date(record[column], column))
            else:
                values.append(as_text(record[column]))
        # The shipment sheet has no origin column. Every plant is in Russia and
        # every filled document origin is Russia. Validation is not run here.
        values.extend(["Russia", None, "in_progress"])
        rows.append(tuple(values))
    insert_rows(connection, "shipments", columns, rows)


def load_documents(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Documents"), DOCUMENT_COLUMNS, "Documents")
    columns = [
        "document_id",
        "shipment_id",
        "document_type",
        "document_number",
        "version",
        "status",
        "is_current",
        "issue_date",
        "issuer_role",
        "grade",
        "batch_number",
        "net_weight_kg",
        "cargo_gross_weight_kg",
        "packaging_tare_kg",
        "bags",
        "net_weight_per_bag_kg",
        "container_number",
        "seal_number",
        "country_of_origin",
        "buyer",
        "currency",
        "demo_price_usd_t",
        "demo_invoice_amount_usd",
    ]
    rows = []
    for record in records(frame):
        version = as_int(record["version"], "version")
        current_version = record["current_version"]
        document_id = as_text(record["document_id"])

        if version is None or is_blank(current_version):
            raise ValueError(f"Document {document_id!r} has no version")

        if not isinstance(current_version, bool):
            raise ValueError(
                f"Document {document_id!r} has invalid current_version: {current_version!r}"
            )
        rows.append(
            (
                document_id,
                as_text(record["shipment_id"]),
                as_text(record["document_type"]),
                as_text(record["document_number"]),
                version,
                as_text(record["status"]),
                1 if current_version else 0,
                as_date(record["issue_date"], "issue_date"),
                as_text(record["issuer_role"]),
                as_text(record["grade"]),
                as_text(record["batch_number"]),
                as_int(record["net_weight_kg"], "net_weight_kg"),
                as_int(record["cargo_gross_weight_kg"], "cargo_gross_weight_kg"),
                as_int(record["packaging_tare_kg"], "packaging_tare_kg"),
                as_int(record["bags"], "bags"),
                as_int(record["net_weight_per_bag_kg"], "net_weight_per_bag_kg"),
                as_text(record["container_number"]),
                as_text(record["seal_number"]),
                as_text(record["country_of_origin"]),
                as_text(record["buyer"]),
                as_text(record["currency"]),
                as_int(record["demo_price_usd_t"], "demo_price_usd_t"),
                as_int(record["demo_invoice_amount_usd"], "demo_invoice_amount_usd"),
            )
        )
    insert_rows(connection, "documents", columns, rows)


def load_rules(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Rules"), RULE_COLUMNS, "Rules")
    rows = [
        tuple(as_text(record[column]) for column in RULE_COLUMNS.values())
        for record in records(frame)
    ]
    insert_rows(connection, "rules", list(RULE_COLUMNS.values()), rows)


def load_expected(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Expected"), EXPECTED_COLUMNS, "Expected")
    rows = [
        tuple(as_text(record[column]) for column in EXPECTED_COLUMNS.values())
        for record in records(frame)
    ]
    insert_rows(connection, "dataset_expected", list(EXPECTED_COLUMNS.values()), rows)


def load_findings(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Findings"), FINDING_COLUMNS, "Findings")
    columns = list(FINDING_COLUMNS.values())
    rows = [
        tuple(as_text(record[column]) for column in columns)
        for record in records(frame)
    ]
    insert_rows(connection, "dataset_findings", columns, rows)


def load_corrections(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Corrections"), CORRECTION_COLUMNS, "Corrections")
    columns = list(CORRECTION_COLUMNS.values())
    rows = [
        tuple(as_text(record[column]) for column in columns)
        for record in records(frame)
    ]
    insert_rows(connection, "dataset_corrections", columns, rows)


def load_tariffs(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Tariffs"), TARIFF_COLUMNS, "Tariffs")
    rows = []
    for record in records(frame):
        rows.append(
            (
                as_text(record["tariff_id"]),
                as_text(record["service"]),
                as_text(record["container_size"]),
                as_int(record["included_storage_days"], "included_storage_days"),
                as_int(record["rate_rub_per_container_day"], "rate_rub_per_container_day"),
                as_bool(record["vat_included"], "vat_included"),
                as_date(record["reference_file_date"], "reference_file_date"),
                as_text(record["section"]),
                as_int(record["page"], "page"),
                as_text(record["source_id"]),
                as_text(record["note"]),
            )
        )
    insert_rows(connection, "tariffs", list(TARIFF_COLUMNS.values()), rows)


def load_cost_examples(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("CostExamples"), COST_COLUMNS, "CostExamples")
    rows = []
    for record in records(frame):
        rows.append(
            tuple(
                as_text(record[column])
                if column in {"example_id", "description"}
                else as_int(record[column], column)
                for column in COST_COLUMNS.values()
            )
        )
    insert_rows(connection, "cost_examples", list(COST_COLUMNS.values()), rows)


def load_sources(connection: sqlite3.Connection) -> None:
    frame = rename_columns(load_sheet("Sources"), SOURCE_COLUMNS, "Sources")
    rows = [
        tuple(as_text(record[column]) for column in SOURCE_COLUMNS.values())
        for record in records(frame)
    ]
    insert_rows(connection, "sources", list(SOURCE_COLUMNS.values()), rows)


def import_workbook(connection: sqlite3.Connection, excel_sha256: str) -> None:
    load_reference_data(connection)
    load_products(connection)
    load_routes(connection)
    load_batches(connection)
    load_shipments(connection)
    load_documents(connection)
    load_rules(connection)
    load_expected(connection)
    load_findings(connection)
    load_corrections(connection)
    load_tariffs(connection)
    load_cost_examples(connection)
    load_sources(connection)
    connection.execute(
        "INSERT INTO app_meta (key, value) VALUES (?, ?)",
        ("excel_sha256", excel_sha256),
    )


def verify(connection: sqlite3.Connection) -> list[str]:
    errors: list[str] = []
    print("Row counts:")
    for table, expected in EXPECTED_COUNTS.items():
        actual = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        status = "ok" if actual == expected else "MISMATCH"
        print(f"  {table:<22} {actual:>4}  expected {expected:<4} {status}")
        if actual != expected:
            errors.append(f"{table} count is {actual}, expected {expected}")

    if using_postgres():
        print("Foreign keys: enforced by PostgreSQL constraints")
    else:
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            errors.append(f"foreign key check failed: {foreign_key_errors}")
        else:
            print("Foreign keys: ok")

    checks = [
        (
            "SELECT net_weight_kg FROM documents WHERE document_id = ?",
            ("DOC-0003-COMMERCIAL_INVOICE",),
            24500,
            "SHP-0003 invoice net weight",
        ),
        (
            "SELECT batch_number FROM documents WHERE document_id = ?",
            ("DOC-0008-QUALITY_CERTIFICATE",),
            "DEMO-B-2027-9999",
            "SHP-0008 certificate batch",
        ),
        (
            "SELECT grade FROM documents WHERE document_id = ?",
            ("DOC-0017-COMMERCIAL_INVOICE",),
            "PP H030 GP/1",
            "SHP-0017 invoice grade",
        ),
        (
            "SELECT cargo_gross_weight_kg FROM documents WHERE document_id = ?",
            ("DOC-0026-PACKING_LIST",),
            22800,
            "SHP-0026 packing list gross weight",
        ),
        (
            "SELECT net_weight_kg FROM documents WHERE document_id = ?",
            ("DOC-0035-CONTRACT_SPECIFICATION",),
            24000,
            "SHP-0035 specification net weight",
        ),
    ]
    for sql, params, expected, label in checks:
        actual = connection.execute(sql, params).fetchone()[0]
        if actual != expected:
            errors.append(f"{label}: got {actual!r}, expected {expected!r}")
        else:
            print(f"Spot check {label}: ok")

    quality_weights = connection.execute(
        """
        SELECT COUNT(*) FROM documents
        WHERE document_type = 'Quality certificate'
          AND net_weight_kg IS NULL
          AND cargo_gross_weight_kg IS NULL
        """
    ).fetchone()[0]
    if quality_weights != 40:
        errors.append(f"quality certificates with empty weights: {quality_weights}")
    else:
        print("Quality certificates keep weight fields empty: ok")

    smgs_drafts = connection.execute(
        """
        SELECT COUNT(*) FROM documents
        WHERE document_type = 'SMGS draft' AND status = 'Draft' AND is_current = 1
        """
    ).fetchone()[0]
    if smgs_drafts != 40:
        errors.append(f"current SMGS drafts: {smgs_drafts}")
    else:
        print("SMGS drafts: ok")

    origin_locked = connection.execute(
        """
        SELECT editable FROM document_types
        WHERE document_type = 'Certificate of origin'
        """
    ).fetchone()[0]
    if origin_locked != 0:
        errors.append("certificate of origin is editable")
    else:
        print("Certificate of origin read-only: ok")

    pending = connection.execute(
        """
        SELECT COUNT(*) FROM shipments
        WHERE validation_status IS NULL
          AND dispatch_status = 'in_progress'
          AND origin_country = 'Russia'
        """
    ).fetchone()[0]
    if pending != 40:
        errors.append(f"shipments awaiting validation: {pending}")
    else:
        print("Shipment status left unset until validation: ok")

    ready = connection.execute(
        """
        SELECT COUNT(*) FROM dataset_expected
        WHERE expected_status = 'Ready for dispatch' AND primary_rule_id IS NULL
        """
    ).fetchone()[0]
    blocked = connection.execute(
        """
        SELECT COUNT(*) FROM dataset_expected
        WHERE expected_status = 'Needs correction' AND primary_rule_id IS NOT NULL
        """
    ).fetchone()[0]
    if ready != 35 or blocked != 5:
        errors.append(f"expected oracle split ready={ready} blocked={blocked}")
    else:
        print("Expected oracle: 35 ready, 5 needs correction: ok")

    return errors


def rebuild_database() -> list[str]:
    before = file_fingerprint(EXCEL_PATH)
    postgres = using_postgres()
    # Only the local SQLite file is rebuilt. PostgreSQL is never dropped:
    # the schema is created if missing and the import is skipped when the
    # database already holds data, so nothing is ever deleted.
    if not postgres and DB_PATH.exists():
        DB_PATH.unlink()
    connection = connect()
    try:
        ensure_schema(connection)
        if postgres:
            existing = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if existing:
                print("PostgreSQL already contains data; import skipped (no data changed).")
                return []
        with connection:
            import_workbook(connection, before[0])
        errors = verify(connection)
    finally:
        connection.close()
    after = file_fingerprint(EXCEL_PATH)
    if before != after:
        errors.append("SIBUR_Dataset.xlsx changed during import")
        print("Excel file: CHANGED")
    else:
        print(f"Excel file unchanged: sha256 {after[0]}")
    return errors


def main() -> int:
    print(f"Workbook: {EXCEL_PATH}")
    if using_postgres():
        print("Database: PostgreSQL (DATABASE_URL)")
    else:
        print(f"Database: {DB_PATH}")
    errors = rebuild_database()
    if errors:
        print("IMPORT FAILED")
        for error in errors:
            print(f"  - {error}")
        return 1
    print("IMPORT PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
