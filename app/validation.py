"""Validation engine for pre-dispatch document checks.

The engine is data driven: it reads the 17 checks from the ``rules`` table and
runs exactly one handler per ``rule_id``. No rule or warning condition is
invented here. Findings are written to the ``findings`` table and every
shipment gets a ``validation_status`` of ``ready`` or ``blocked``.

Run the engine and its oracle self-check with::

    python -m app.validation

The module never rebuilds the database. It only reads the seeded data and
writes the live ``findings`` rows and the ``shipments.validation_status``
column.
"""

from __future__ import annotations

import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from app.db import connect, lock_shipment
from app import tasks

SEVERITY_BLOCK = "Block"

# Required document types for rule D01. SMGS draft is deliberately not required.
REQUIRED_DOCUMENT_TYPES = (
    "Contract specification",
    "Commercial invoice",
    "Packing list",
    "Quality certificate",
    "Certificate of origin",
)

DEMO_APPROVED_STATUS = "Approved (demo)"

# ISO 6346 letter values used by the container check-digit calculation.
_LETTER_VALUES = {
    "A": 10, "B": 12, "C": 13, "D": 14, "E": 15, "F": 16, "G": 17, "H": 18,
    "I": 19, "J": 20, "K": 21, "L": 23, "M": 24, "N": 25, "O": 26, "P": 27,
    "Q": 28, "R": 29, "S": 30, "T": 31, "U": 32, "V": 34, "W": 35, "X": 36,
    "Y": 37, "Z": 38,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: object) -> str | None:
    """Render a value for the TEXT finding columns, mirroring the importer."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return format(value, "g")
    return str(value)


def container_check_digit(container_number: str) -> int | None:
    """Return the ISO 6346 check digit, or ``None`` when the format is invalid."""
    if not isinstance(container_number, str) or len(container_number) != 11:
        return None
    owner = container_number[:4]
    serial = container_number[4:]
    if not owner.isalpha() or not owner.isupper():
        return None
    if not serial.isdigit():
        return None
    values = [_LETTER_VALUES[char] for char in owner]
    values.extend(int(char) for char in serial[:6])
    total = sum(value * (2 ** position) for position, value in enumerate(values))
    remainder = total % 11
    return 0 if remainder == 10 else remainder


def is_valid_container_number(container_number: str) -> bool:
    """Check ISO 6346 format: four letters, seven digits, correct check digit."""
    digit = container_check_digit(container_number)
    if digit is None:
        return False
    return int(container_number[10]) == digit


@dataclass
class Finding:
    """One rule violation for a shipment, ready to be stored."""

    rule_id: str
    document_id: str | None
    field_name: str | None
    expected_value: str | None
    actual_value: str | None
    description: str
    severity: str
    responsible_role: str | None


@dataclass
class Context:
    """Everything a rule handler needs for a single shipment."""

    shipment: sqlite3.Row
    documents: list[sqlite3.Row]
    rules: dict[str, sqlite3.Row]
    document_types: dict[str, sqlite3.Row]
    detected_at: str
    shipment_grade: str | None = None

    def owner_role(self, document_type: str | None) -> str | None:
        if document_type is None:
            return None
        entry = self.document_types.get(document_type)
        return entry["owner_role"] if entry is not None else None

    def finding(
        self,
        rule_id: str,
        *,
        document_id: str | None = None,
        field_name: str | None = None,
        expected_value: object = None,
        actual_value: object = None,
        responsible_role: str | None = None,
    ) -> Finding:
        rule = self.rules[rule_id]
        return Finding(
            rule_id=rule_id,
            document_id=document_id,
            field_name=field_name,
            expected_value=_text(expected_value),
            actual_value=_text(actual_value),
            description=rule["check_name"],
            severity=rule["severity"],
            responsible_role=responsible_role,
        )


def _collect(
    ctx: Context,
    factory: Callable[[sqlite3.Row], Finding | None],
) -> list[Finding]:
    """Run a per-document rule and keep the non-empty results."""
    results: list[Finding] = []
    for document in ctx.documents:
        finding = factory(document)
        if finding is not None:
            results.append(finding)
    return results


def _match_shipment_field(
    ctx: Context,
    rule_id: str,
    document: sqlite3.Row,
    field: str,
    expected: object,
) -> Finding | None:
    """Compare a populated document field against the shipment value."""
    actual = document[field]
    if actual is None:
        return None
    if actual != expected:
        return ctx.finding(
            rule_id,
            document_id=document["document_id"],
            field_name=field,
            expected_value=expected,
            actual_value=actual,
            responsible_role=ctx.owner_role(document["document_type"]),
        )
    return None


def _rule_d01(ctx: Context) -> list[Finding]:
    present = {document["document_type"] for document in ctx.documents}
    findings: list[Finding] = []
    for document_type in REQUIRED_DOCUMENT_TYPES:
        if document_type not in present:
            findings.append(
                ctx.finding(
                    "D01",
                    field_name="document_type",
                    expected_value=document_type,
                    actual_value="missing",
                    responsible_role=ctx.owner_role(document_type),
                )
            )
    return findings


def _rule_v01(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    for document in ctx.documents:
        if document["document_type"] not in REQUIRED_DOCUMENT_TYPES:
            continue
        if document["status"] != DEMO_APPROVED_STATUS:
            findings.append(
                ctx.finding(
                    "V01",
                    document_id=document["document_id"],
                    field_name="status",
                    expected_value=DEMO_APPROVED_STATUS,
                    actual_value=document["status"],
                    responsible_role=ctx.owner_role(document["document_type"]),
                )
            )
    return findings


def _rule_g01(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(ctx, "G01", doc, "grade", ctx.shipment_grade),
    )


def _rule_b01(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(
            ctx, "B01", doc, "batch_number", ctx.shipment["batch_number"]
        ),
    )


def _rule_w01(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(
            ctx, "W01", doc, "net_weight_kg", ctx.shipment["net_weight_kg"]
        ),
    )


def _rule_w02(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(
            ctx, "W02", doc, "cargo_gross_weight_kg", ctx.shipment["cargo_gross_weight_kg"]
        ),
    )


def _rule_w03(ctx: Context) -> list[Finding]:
    def factory(document: sqlite3.Row) -> Finding | None:
        net = document["net_weight_kg"]
        bags = document["bags"]
        per_bag = document["net_weight_per_bag_kg"]
        if net is None or bags is None or per_bag is None:
            return None
        expected = bags * per_bag
        if net != expected:
            return ctx.finding(
                "W03",
                document_id=document["document_id"],
                field_name="net_weight_kg",
                expected_value=expected,
                actual_value=net,
                responsible_role=ctx.owner_role(document["document_type"]),
            )
        return None

    return _collect(ctx, factory)


def _rule_w04(ctx: Context) -> list[Finding]:
    def factory(document: sqlite3.Row) -> Finding | None:
        gross = document["cargo_gross_weight_kg"]
        net = document["net_weight_kg"]
        if gross is None or net is None:
            return None
        if gross < net:
            return ctx.finding(
                "W04",
                document_id=document["document_id"],
                field_name="cargo_gross_weight_kg",
                expected_value="gross >= net",
                actual_value=gross,
                responsible_role=ctx.owner_role(document["document_type"]),
            )
        return None

    return _collect(ctx, factory)


def _rule_w05(ctx: Context) -> list[Finding]:
    def factory(document: sqlite3.Row) -> Finding | None:
        gross = document["cargo_gross_weight_kg"]
        net = document["net_weight_kg"]
        tare = document["packaging_tare_kg"]
        if gross is None or net is None or tare is None:
            return None
        expected = net + tare
        if gross != expected:
            return ctx.finding(
                "W05",
                document_id=document["document_id"],
                field_name="cargo_gross_weight_kg",
                expected_value=expected,
                actual_value=gross,
                responsible_role=ctx.owner_role(document["document_type"]),
            )
        return None

    return _collect(ctx, factory)


def _rule_p01(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(ctx, "P01", doc, "bags", ctx.shipment["bags"]),
    )


def _rule_c01(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(
            ctx, "C01", doc, "container_number", ctx.shipment["container_number"]
        ),
    )


def _rule_c02(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(
            ctx, "C02", doc, "seal_number", ctx.shipment["seal_number"]
        ),
    )


def _rule_c03(ctx: Context) -> list[Finding]:
    def factory(document: sqlite3.Row) -> Finding | None:
        number = document["container_number"]
        if number is None:
            return None
        if not is_valid_container_number(number):
            return ctx.finding(
                "C03",
                document_id=document["document_id"],
                field_name="container_number",
                expected_value="valid ISO 6346 container number",
                actual_value=number,
                responsible_role=ctx.owner_role(document["document_type"]),
            )
        return None

    return _collect(ctx, factory)


def _rule_o01(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(
            ctx, "O01", doc, "country_of_origin", ctx.shipment["origin_country"]
        ),
    )


def _rule_u01(ctx: Context) -> list[Finding]:
    return _collect(
        ctx,
        lambda doc: _match_shipment_field(ctx, "U01", doc, "buyer", ctx.shipment["buyer"]),
    )


def _rule_t01(ctx: Context) -> list[Finding]:
    def factory(document: sqlite3.Row) -> Finding | None:
        issue_date = document["issue_date"]
        planned = ctx.shipment["planned_dispatch"]
        if issue_date is None or planned is None:
            return None
        if issue_date > planned:
            return ctx.finding(
                "T01",
                document_id=document["document_id"],
                field_name="issue_date",
                expected_value=planned,
                actual_value=issue_date,
                responsible_role=ctx.owner_role(document["document_type"]),
            )
        return None

    return _collect(ctx, factory)


def _rule_m01(ctx: Context) -> list[Finding]:
    def factory(document: sqlite3.Row) -> Finding | None:
        amount = document["demo_invoice_amount_usd"]
        net = document["net_weight_kg"]
        price = document["demo_price_usd_t"]
        if amount is None or net is None or price is None:
            return None
        expected = int(round(net * price / 1000))
        if amount != expected:
            return ctx.finding(
                "M01",
                document_id=document["document_id"],
                # The workbook names this field invoice_amount_usd_demo.
                field_name="invoice_amount_usd_demo",
                expected_value=expected,
                actual_value=amount,
                responsible_role=ctx.owner_role(document["document_type"]),
            )
        return None

    return _collect(ctx, factory)


# Exactly one handler per stored rule_id. Order matches the rules table.
RULE_HANDLERS: dict[str, Callable[[Context], list[Finding]]] = {
    "D01": _rule_d01,
    "V01": _rule_v01,
    "G01": _rule_g01,
    "B01": _rule_b01,
    "W01": _rule_w01,
    "W02": _rule_w02,
    "W03": _rule_w03,
    "W04": _rule_w04,
    "W05": _rule_w05,
    "P01": _rule_p01,
    "C01": _rule_c01,
    "C02": _rule_c02,
    "C03": _rule_c03,
    "O01": _rule_o01,
    "U01": _rule_u01,
    "T01": _rule_t01,
    "M01": _rule_m01,
}


def load_rules(connection: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {
        row["rule_id"]: row
        for row in connection.execute("SELECT * FROM rules")
    }


def load_document_types(connection: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {
        row["document_type"]: row
        for row in connection.execute("SELECT * FROM document_types")
    }


def validate_shipment(
    connection: sqlite3.Connection,
    shipment_id: str,
    *,
    rules: dict[str, sqlite3.Row] | None = None,
    document_types: dict[str, sqlite3.Row] | None = None,
    detected_at: str | None = None,
) -> list[Finding]:
    """Run every stored rule for one shipment and return its findings."""
    shipment = connection.execute(
        "SELECT * FROM shipments WHERE shipment_id = ?", (shipment_id,)
    ).fetchone()
    if shipment is None:
        raise ValueError(f"Unknown shipment: {shipment_id}")

    documents = connection.execute(
        """
        SELECT * FROM documents
        WHERE shipment_id = ? AND is_current = 1
        ORDER BY document_id
        """,
        (shipment_id,),
    ).fetchall()

    rules = rules if rules is not None else load_rules(connection)
    document_types = (
        document_types if document_types is not None else load_document_types(connection)
    )

    # A shipment has no grade column. The grade comes from its batch.
    batch = connection.execute(
        "SELECT grade FROM batches WHERE batch_number = ?",
        (shipment["batch_number"],),
    ).fetchone()
    shipment_grade = batch["grade"] if batch is not None else None

    context = Context(
        shipment=shipment,
        documents=list(documents),
        rules=rules,
        document_types=document_types,
        detected_at=detected_at or _now(),
        shipment_grade=shipment_grade,
    )

    findings: list[Finding] = []
    for rule_id, handler in RULE_HANDLERS.items():
        if rule_id not in rules:
            # Only rules stored in the database are enforced.
            continue
        findings.extend(handler(context))
    return findings


def run_validation(
    connection: sqlite3.Connection,
    shipment_ids: list[str] | None = None,
) -> dict[str, dict[str, object]]:
    """Validate shipments, store findings, and set ready/blocked status.

    Existing findings for each processed shipment are replaced, so the call is
    idempotent. Returns a mapping of shipment id to status and findings.
    """
    rules = load_rules(connection)
    unknown = sorted(set(rules) - set(RULE_HANDLERS))
    if unknown:
        raise ValueError(f"Database has rule ids without handlers: {unknown}")
    document_types = load_document_types(connection)

    if shipment_ids is None:
        shipment_ids = [
            row["shipment_id"]
            for row in connection.execute(
                "SELECT shipment_id FROM shipments ORDER BY shipment_id"
            )
        ]
    else:
        shipment_ids = list(shipment_ids)

    detected_at = _now()
    results: dict[str, dict[str, object]] = {}

    with connection:
        for shipment_id in shipment_ids:
            lock_shipment(connection, shipment_id)
            findings = validate_shipment(
                connection,
                shipment_id,
                rules=rules,
                document_types=document_types,
                detected_at=detected_at,
            )
            connection.execute(
                "DELETE FROM findings WHERE shipment_id = ?", (shipment_id,)
            )
            connection.executemany(
                """
                INSERT INTO findings (
                    shipment_id, rule_id, document_id, field_name,
                    expected_value, actual_value, description,
                    severity, responsible_role, detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        shipment_id,
                        finding.rule_id,
                        finding.document_id,
                        finding.field_name,
                        finding.expected_value,
                        finding.actual_value,
                        finding.description,
                        finding.severity,
                        finding.responsible_role,
                        detected_at,
                    )
                    for finding in findings
                ],
            )
            blocked = any(
                finding.severity == SEVERITY_BLOCK for finding in findings
            )
            status = "blocked" if blocked else "ready"
            connection.execute(
                "UPDATE shipments SET validation_status = ? WHERE shipment_id = ?",
                (status, shipment_id),
            )
            tasks.sync_shipment_tasks(
                connection, shipment_id, timestamp=detected_at
            )
            results[shipment_id] = {"status": status, "findings": findings}

    return results


def verify(connection: sqlite3.Connection) -> list[str]:
    """Compare the live findings and statuses with the workbook oracle."""
    errors: list[str] = []

    live = connection.execute(
        """
        SELECT shipment_id, rule_id, document_id, field_name,
               expected_value, actual_value, description
        FROM findings
        """
    ).fetchall()
    oracle = connection.execute(
        """
        SELECT shipment_id, rule_id, document_id, field_name,
               expected_value, actual_value, description
        FROM dataset_findings
        """
    ).fetchall()

    def key(row: sqlite3.Row) -> tuple:
        return (
            row["shipment_id"],
            row["rule_id"],
            row["document_id"],
            row["field_name"],
            row["expected_value"],
            row["actual_value"],
            row["description"],
        )

    live_set = sorted(key(row) for row in live)
    oracle_set = sorted(key(row) for row in oracle)

    print(f"Live findings:   {len(live_set)}")
    print(f"Oracle findings: {len(oracle_set)}")
    if live_set != oracle_set:
        errors.append("live findings do not match dataset_findings")
        for row in oracle_set:
            if row not in live_set:
                print(f"  missing: {row}")
        for row in live_set:
            if row not in oracle_set:
                print(f"  unexpected: {row}")
    else:
        print("Findings match dataset_findings: ok")

    expected_rows = connection.execute(
        "SELECT shipment_id, expected_status FROM dataset_expected ORDER BY shipment_id"
    ).fetchall()
    mismatches = 0
    for row in expected_rows:
        want = "ready" if row["expected_status"] == "Ready for dispatch" else "blocked"
        actual = connection.execute(
            "SELECT validation_status FROM shipments WHERE shipment_id = ?",
            (row["shipment_id"],),
        ).fetchone()[0]
        if actual != want:
            mismatches += 1
            errors.append(
                f"{row['shipment_id']} status is {actual!r}, expected {want!r}"
            )

    ready = connection.execute(
        "SELECT COUNT(*) FROM shipments WHERE validation_status = 'ready'"
    ).fetchone()[0]
    blocked = connection.execute(
        "SELECT COUNT(*) FROM shipments WHERE validation_status = 'blocked'"
    ).fetchone()[0]
    unset = connection.execute(
        "SELECT COUNT(*) FROM shipments WHERE validation_status IS NULL"
    ).fetchone()[0]
    print(f"Statuses: ready={ready} blocked={blocked} unset={unset}")
    if mismatches == 0:
        print("Statuses match dataset_expected: ok")

    return errors


def main() -> int:
    print("Validation engine")
    connection = connect()
    try:
        results = run_validation(connection)
        errors = verify(connection)
    finally:
        connection.close()

    if errors:
        print("VALIDATION FAILED")
        for error in errors:
            print(f"  - {error}")
        return 1
    print("VALIDATION PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
