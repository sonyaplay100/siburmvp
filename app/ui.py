"""Russian-language Streamlit application for the SIBUR pre-dispatch check.

Sections: Рабочий стол, Реестр отправок, Документы, Проверка документов,
Подтверждение отправки, Аналитика и отчёты, Профиль.

The visual design is a premium enterprise SaaS style (dark navy sidebar, white
canvas, light grey sections, restrained blue accent). Authentication,
permissions, the validation engine, dispatch protection and the database are
reused unchanged. The only database change is the additive ``display_name``
column handled by ``app.profile``.

Run with:

    streamlit run app/ui.py
"""

from __future__ import annotations

import html
import math
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

# When run via ``streamlit run app/ui.py`` the script directory (app/) is on
# sys.path, not the project root. Add the root so ``import app`` resolves.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app import auth, dispatch, profile, validation  # noqa: E402
from app.db import connect, ensure_schema  # noqa: E402

# --------------------------------------------------------------------------
# Design system
# --------------------------------------------------------------------------

_CSS = """
<style>
  :root {
    --navy: #172B4D; --accent: #2878C7; --bg: #F5F7FA; --card: #FFFFFF;
    --border: #E4E7EC; --text: #344054; --muted: #667085;
    --green: #1E7A4D; --red: #B93A3A; --amber: #9A6B00;
    --heading: #172B4D; --label: #667085;
    color-scheme: light;
  }
  html, body, .stApp, [data-testid="stAppViewContainer"] {
    background: #F5F7FA; color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                 "Helvetica Neue", Arial, sans-serif;
  }
  .block-container { padding-top: 2.2rem; max-width: 1180px; }

  /* Headings stay dark on the light canvas. `!important` beats the emotion
     class colour Streamlit applies to headings (the white-on-white cause). */
  h1, h2, h3, h4, h5, h6,
  .stMarkdown h1, .stMarkdown h2, .stMarkdown h3, .stMarkdown h4,
  [data-testid="stMarkdownContainer"] h1,
  [data-testid="stMarkdownContainer"] h2,
  [data-testid="stMarkdownContainer"] h3,
  [data-testid="stMarkdownContainer"] h4,
  [data-testid="stHeading"] h1, [data-testid="stHeading"] h2,
  [data-testid="stHeading"] h3, [data-testid="stHeading"] h4,
  [data-testid="stHeadingWithActionElements"] h1,
  [data-testid="stHeadingWithActionElements"] h2,
  [data-testid="stHeadingWithActionElements"] h3,
  [data-testid="stHeadingWithActionElements"] h4 {
    color: var(--heading) !important; letter-spacing: -0.01em;
  }
  .page-sub { color: var(--muted); margin-top: -0.55rem; margin-bottom: 1.1rem; }
  .muted { color: var(--muted); font-size: 13px; }

  /* Body copy */
  .stMarkdown, .stMarkdown p, .stMarkdown li,
  [data-testid="stMarkdownContainer"] p,
  [data-testid="stMarkdownContainer"] li,
  [data-testid="stWidgetLabel"] label { color: var(--text); }
  [data-testid="stCaptionContainer"], .page-sub, .muted { color: var(--muted); }
  a { color: var(--accent); }

  /* Metrics */
  [data-testid="stMetricValue"], [data-testid="stMetricValue"] * { color: var(--navy) !important; }
  [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * { color: var(--muted) !important; }

  /* ---------- Sidebar ---------- */
  section[data-testid="stSidebar"] { background: #14243A; border-right: 1px solid #0E1A2B; }
  section[data-testid="stSidebar"] * { color: #E6ECF3; }
  section[data-testid="stSidebar"] h1, section[data-testid="stSidebar"] h2,
  section[data-testid="stSidebar"] h3 { color: #FFFFFF !important; }
  section[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,0.12); }
  .brand { padding: 4px 2px 10px; }
  .brand-title { font-size: 24px; font-weight: 800; color: #FFFFFF; letter-spacing: 0.02em; }
  .brand-sub { font-size: 12.5px; color: #9FB0C4; margin-top: 2px; letter-spacing: 0.06em;
               text-transform: uppercase; }
  .user-name { font-size: 14.5px; font-weight: 600; color: #FFFFFF; }
  .user-role { font-size: 12.5px; color: #9FB0C4; margin-top: 1px; }

  section[data-testid="stSidebar"] div[role="radiogroup"] { gap: 3px; }
  section[data-testid="stSidebar"] label[data-baseweb="radio"] {
    padding: 9px 12px; border-radius: 8px; margin: 1px 0; cursor: pointer;
    color: #C7D2DF; font-size: 14.5px; transition: background 0.15s ease; }
  section[data-testid="stSidebar"] label[data-baseweb="radio"]:hover { background: rgba(255,255,255,0.06); }
  section[data-testid="stSidebar"] label[data-baseweb="radio"]:has(input:checked) {
    background: rgba(40,120,199,0.22); box-shadow: inset 3px 0 0 var(--accent);
    color: #FFFFFF; font-weight: 600; }
  section[data-testid="stSidebar"] label[data-baseweb="radio"] > div:first-child { display: none; }
  section[data-testid="stSidebar"] .stButton > button {
    background: transparent; border: 1px solid rgba(255,255,255,0.28);
    color: #FFFFFF; border-radius: 8px; font-weight: 600; }
  section[data-testid="stSidebar"] .stButton > button:hover {
    background: rgba(255,255,255,0.10); border-color: rgba(255,255,255,0.5); }

  /* ---------- Buttons ---------- */
  .stButton > button { border-radius: 8px; border: 1px solid #D8DEE6;
    font-weight: 600; color: var(--navy); background: #FFFFFF; }
  .stButton > button:hover { border-color: var(--accent); color: var(--accent); }
  .stButton > button[kind="primary"] { background: var(--accent);
    border-color: var(--accent); color: #FFFFFF; }
  .stButton > button[kind="primary"]:hover { background: #1F66AC; border-color: #1F66AC; color: #FFFFFF; }

  /* ---------- KPI cards ---------- */
  .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin: 6px 0 22px; }
  .kpi { background: #FFFFFF; border: 1px solid var(--border);
         border-radius: 12px; padding: 18px 20px; border-top: 3px solid var(--border);
         box-shadow: 0 1px 2px rgba(16,24,40,0.04); }
  .kpi.kpi-accent { border-top-color: var(--accent); }
  .kpi.kpi-ready { border-top-color: var(--green); }
  .kpi.kpi-blocked { border-top-color: var(--red); }
  .kpi .kpi-label { color: var(--label); font-size: 12px; font-weight: 700;
                    text-transform: uppercase; letter-spacing: 0.05em; }
  .kpi .kpi-value { color: var(--navy); font-size: 30px; font-weight: 700; margin-top: 6px; }

  /* ---------- Panels / cards ---------- */
  .panel { background: #FFFFFF; border: 1px solid var(--border);
           border-radius: 12px; padding: 20px 22px; margin-bottom: 18px; }
  .panel-title { font-size: 15px; font-weight: 700; color: var(--navy); margin-bottom: 14px; }
  .info-card { background: #FFFFFF; border: 1px solid var(--border);
               border-radius: 12px; padding: 20px 22px; margin-bottom: 18px; }
  .info-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px 24px; }
  .info-grid .k { color: var(--muted); font-size: 12.5px; }
  .info-grid .v { color: var(--text); font-size: 15px; font-weight: 600; margin-top: 2px; }

  /* ---------- Badges ---------- */
  .badge { display: inline-block; padding: 3px 11px; border-radius: 999px;
           font-size: 12.5px; font-weight: 600; }
  .badge-ready { background: #E6F4EC; color: #1E7A4D; }
  .badge-blocked { background: #FBE7E7; color: #B93A3A; }
  .badge-progress { background: #EAF1FA; color: #2266A8; }
  .badge-none { background: #EEF1F4; color: #5B6672; }
  .badge-amber { background: #FCF3DF; color: var(--amber); }

  /* ---------- Readiness donut (pure CSS, always renders) ---------- */
  .chart-row { display: flex; align-items: center; gap: 30px; flex-wrap: wrap; }
  .donut { width: 180px; height: 180px; border-radius: 50%; position: relative; flex: 0 0 auto; }
  .donut::after { content: ""; position: absolute; inset: 36px; background: #FFFFFF; border-radius: 50%; }
  .donut-center { position: absolute; inset: 0; display: flex; flex-direction: column;
                  align-items: center; justify-content: center; z-index: 2; }
  .donut-center .dc-value { font-size: 26px; font-weight: 800; color: var(--navy); line-height: 1.1; }
  .donut-center .dc-label { font-size: 11px; color: var(--muted); text-transform: uppercase;
                            letter-spacing: 0.05em; margin-top: 2px; }
  .legend { display: flex; flex-direction: column; gap: 12px; min-width: 230px; }
  .legend-row { display: flex; align-items: center; gap: 10px; font-size: 14px; color: var(--text); }
  .legend-dot { width: 12px; height: 12px; border-radius: 3px; flex: 0 0 auto; }
  .legend-value { margin-left: auto; font-weight: 700; color: var(--navy); }

  /* ---------- Task cards (compact, scannable) ---------- */
  .task-head { display: flex; justify-content: space-between; align-items: flex-start;
               gap: 16px; flex-wrap: wrap; margin-bottom: 12px; }
  .task-title { display: flex; align-items: center; gap: 10px;
                font-size: 16px; font-weight: 700; color: var(--navy); }
  .task-status { display: inline-block; padding: 2px 10px; border-radius: 999px;
                 font-size: 12px; font-weight: 600; background: #FBE7E7; color: #B93A3A; }
  .task-meta { color: var(--muted); font-size: 12.5px; margin-top: 4px; }
  .task-count { color: #B93A3A; font-size: 13px; font-weight: 700; white-space: nowrap; }

  .table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
  table.findings { width: 100%; border-collapse: collapse; font-size: 13px; }
  table.findings th { background: #F5F7FA; color: var(--muted); font-weight: 700;
                      text-align: left; padding: 9px 12px; white-space: nowrap;
                      border-bottom: 1px solid var(--border); }
  table.findings td { padding: 9px 12px; color: var(--text); border-bottom: 1px solid #EEF1F4;
                      vertical-align: top; }
  table.findings tr:last-child td { border-bottom: none; }
  table.findings td.rule { font-weight: 700; color: #B93A3A; white-space: nowrap; }
  table.findings td.exp { color: #1E7A4D; font-weight: 600; white-space: nowrap; }
  table.findings td.act { color: #B93A3A; font-weight: 600; white-space: nowrap; }

  /* Task action row: compact, left-aligned, never stretched or overlapping */
  div[class*="st-key-task_actions"] { position: static; margin: 14px 0 2px; }
  div[class*="st-key-task_actions"] [data-testid="stButton"] > button {
    width: auto; min-width: 0; flex: 0 0 auto;
  }

  /* ---------- Registry: native Streamlit data grid ---------- */
  /* The table is rendered by st.dataframe (glide-data-grid canvas), so no
     fragile per-cell CSS is needed. Only the summary line is styled here. */
  .reg-summary { color: var(--muted); font-size: 13px; margin: 4px 0 12px; }

  /* ---------- Empty state ---------- */
  .empty-state { background: #FFFFFF; border: 1px dashed var(--border); border-radius: 12px;
                 padding: 26px; text-align: center; color: var(--muted); font-size: 14px; }

  /* ---------- Inputs ---------- */
  input, textarea, [data-baseweb="input"], [data-baseweb="base-input"],
  [data-baseweb="select"] > div {
    background: #FFFFFF !important; color: var(--text) !important;
    border-color: #D0D5DD !important;
  }
  input::placeholder, textarea::placeholder { color: #98A2B3 !important; }

  /* ---------- Dropdown menus ---------- */
  [data-baseweb="popover"] ul, [role="listbox"], [role="option"] {
    background: #FFFFFF !important; color: var(--text) !important;
  }
  [role="option"]:hover, [aria-selected="true"][role="option"] { background: #F0F5FB !important; }

  /* ---------- Tables ---------- */
  [data-testid="stDataFrame"], [data-testid="stTable"] { background: #FFFFFF; border-radius: 10px; }
  [data-testid="stDataFrame"] * { color: var(--text); }

  /* ---------- Tabs / expanders / alerts ---------- */
  [data-testid="stTabs"] button { color: var(--text); }
  [data-testid="stTabs"] button[aria-selected="true"] { color: var(--accent); }
  div[data-testid="stExpander"] { border: 1px solid #DCE3EC; border-radius: 10px; background: #FFFFFF; }
  div[data-testid="stExpander"] details summary { font-weight: 600; color: var(--navy); }
  [data-testid="stAlert"] { color: var(--text); }

  /* ---------- Login ---------- */
  .login-brand { text-align: center; margin-bottom: 14px; }
  .login-brand h1 { color: var(--navy) !important; font-size: 30px; font-weight: 800; margin-bottom: 4px; }
  .login-brand p { color: var(--muted); margin: 0; }
  .login-title { font-size: 18px; font-weight: 700; color: var(--navy); margin-bottom: 8px; }

  /* ---------- Tooltip ---------- */
  [data-testid="stTooltipContent"] { background: #172B4D; color: #FFFFFF; }
</style>
"""


def _inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def _label(mapping: dict, key, fallback: str | None = None) -> str:
    if key in mapping:
        return mapping[key]
    return fallback if fallback is not None else str(key)


def _rows(connection: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in connection.execute(sql, params).fetchall()]


def _validation_tone(status) -> str:
    return {"ready": "ready", "blocked": "blocked", "warning": "amber"}.get(status, "none")


def _badge(text: str, tone: str) -> str:
    return f'<span class="badge badge-{tone}">{text}</span>'


def _kpi_cards(cards: list[tuple[str, object, str]]) -> None:
    html = '<div class="kpi-grid">'
    for label, value, tone in cards:
        css = f" kpi-{tone}" if tone else ""
        html += (
            f'<div class="kpi{css}"><div class="kpi-label">{label}</div>'
            f'<div class="kpi-value">{value}</div></div>'
        )
    html += "</div>"
    st.markdown(html, unsafe_allow_html=True)


def _info_card(items: list[tuple[str, object]]) -> None:
    cells = "".join(
        f'<div><div class="k">{label}</div><div class="v">{value}</div></div>'
        for label, value in items
    )
    st.markdown(
        f'<div class="info-card"><div class="info-grid">{cells}</div></div>',
        unsafe_allow_html=True,
    )


def _status_colors(value: str) -> str:
    if value == "Готово":
        return "color:#1E7A4D;font-weight:600;"
    if value == "Заблокировано":
        return "color:#B93A3A;font-weight:600;"
    if value in ("Отправлено", "Текущая"):
        return "color:#2266A8;font-weight:600;"
    return "color:#5B6672;"


def _status_styler(frame: pd.DataFrame, columns: list[str]):
    styler = frame.style
    for column in columns:
        if column in frame.columns:
            styler = styler.map(_status_colors, subset=[column])
    return styler


def _registry_status_style(value: str) -> str:
    """Cell styling for the registry status column.

    Green for ``Готова`` and red for ``Заблокирована`` so the two states stay
    visually distinct inside the native data grid (no DOM/CSS hacks required).
    """
    if value == "Готова":
        return "background-color:#E6F4EC;color:#1E7A4D;font-weight:700;"
    if value == "Заблокирована":
        return "background-color:#FBE7E7;color:#B93A3A;font-weight:700;"
    return ""


def _readiness_chart(ready: int, blocked: int) -> None:
    """Ready vs Blocked donut from real counts, rendered with pure CSS.

    A CSS ``conic-gradient`` always renders (no Vega/Altair component that can
    fail and leave an empty or raw-SVG artifact) and shows a readable centre
    value plus a legend with real numbers.
    """
    total = ready + blocked
    if total == 0:
        st.markdown(
            '<div class="empty-state">Недостаточно данных для диаграммы.</div>',
            unsafe_allow_html=True,
        )
        return
    ready_pct = round(ready / total * 100)
    blocked_pct = 100 - ready_pct
    ready_deg = ready_pct * 3.6
    gradient = (
        f"conic-gradient(#1E7A4D 0deg {ready_deg:.2f}deg, "
        f"#B93A3A {ready_deg:.2f}deg 360deg)"
    )
    st.markdown(
        f"""
        <div class="panel">
          <div class="panel-title">Готовность отправок</div>
          <div class="chart-row">
            <div class="donut" style="background:{gradient};">
              <div class="donut-center">
                <div class="dc-value">{ready_pct}%</div>
                <div class="dc-label">готовы</div>
              </div>
            </div>
            <div class="legend">
              <div class="legend-row">
                <span class="legend-dot" style="background:#1E7A4D;"></span>
                Готовы к отправке
                <span class="legend-value">{ready}</span>
              </div>
              <div class="legend-row">
                <span class="legend-dot" style="background:#B93A3A;"></span>
                Требуют исправления
                <span class="legend-value">{blocked}</span>
              </div>
              <div class="legend-row" style="color:#667085;">
                Всего отправок
                <span class="legend-value">{total}</span>
              </div>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------
# Russian labels
# --------------------------------------------------------------------------

ROLE_LABELS = {
    "sales_manager": "Менеджер по продажам",
    "plant_laboratory": "Лаборатория завода",
    "logistics_coordinator": "Координатор логистики",
    "customs_broker": "Таможенный брокер",
    "head_of_rail_logistics": "Руководитель ЖД-логистики",
}

DOC_TYPE_LABELS = {
    "Contract specification": "Спецификация к контракту",
    "Commercial invoice": "Коммерческий счёт",
    "Packing list": "Упаковочный лист",
    "Quality certificate": "Сертификат качества",
    "Certificate of origin": "Сертификат происхождения",
    "SMGS draft": "Черновик СМГС",
}

VALIDATION_LABELS = {
    "ready": "Готово", "blocked": "Заблокировано",
    "warning": "Предупреждение", None: "Не проверено",
}
DISPATCH_LABELS = {"in_progress": "В работе", "dispatched": "Отправлено"}
SEVERITY_LABELS = {"Block": "Блокирующая"}

RULE_LABELS = {
    "D01": "Наличие по одному актуальному документу каждого обязательного типа",
    "V01": "Основные документы согласованы (черновик СМГС допустим)",
    "G01": "Марка продукта соответствует отправке",
    "B01": "Номер партии соответствует отправке",
    "W01": "Масса нетто соответствует отправке",
    "W02": "Масса брутто груза соответствует отправке",
    "W03": "Масса нетто соответствует количеству мест",
    "W04": "Масса брутто не меньше массы нетто",
    "W05": "Масса брутто включает упаковку",
    "P01": "Количество мест соответствует отправке",
    "C01": "Номер контейнера совпадает",
    "C02": "Номер пломбы совпадает",
    "C03": "Формат номера контейнера и контрольная цифра",
    "O01": "Страна происхождения совпадает",
    "U01": "Покупатель совпадает",
    "T01": "Дата документа не позже плановой отправки",
    "M01": "Сумма счёта соответствует массе и цене",
}

RULE_FIELDS = {
    "D01": "document_type", "V01": "status", "G01": "grade", "B01": "batch_number",
    "W01": "net_weight_kg", "W02": "cargo_gross_weight_kg", "W03": "net_weight_kg",
    "W04": "cargo_gross_weight_kg", "W05": "cargo_gross_weight_kg", "P01": "bags",
    "C01": "container_number", "C02": "seal_number", "C03": "container_number",
    "O01": "country_of_origin", "U01": "buyer", "T01": "issue_date",
    "M01": "invoice_amount_usd_demo",
}

FIELD_LABELS = {
    "document_type": "Тип документа", "grade": "Марка", "batch_number": "Номер партии",
    "net_weight_kg": "Масса нетто, кг", "cargo_gross_weight_kg": "Масса брутто груза, кг",
    "packaging_tare_kg": "Масса упаковки, кг", "bags": "Количество мест",
    "net_weight_per_bag_kg": "Масса нетто на место, кг", "container_number": "Номер контейнера",
    "seal_number": "Номер пломбы", "country_of_origin": "Страна происхождения",
    "buyer": "Покупатель", "issue_date": "Дата документа",
    "invoice_amount_usd_demo": "Сумма счёта, USD", "demo_price_usd_t": "Цена, USD/т",
    "status": "Статус",
}

DOC_FIELD_ORDER = [
    ("document_number", "Номер документа"), ("version", "Версия"),
    ("status", "Статус"), ("issue_date", "Дата документа"),
    ("grade", "Марка"), ("batch_number", "Номер партии"),
    ("net_weight_kg", "Масса нетто, кг"), ("cargo_gross_weight_kg", "Масса брутто груза, кг"),
    ("packaging_tare_kg", "Масса упаковки, кг"), ("bags", "Количество мест"),
    ("net_weight_per_bag_kg", "Масса нетто на место, кг"), ("container_number", "Номер контейнера"),
    ("seal_number", "Номер пломбы"), ("country_of_origin", "Страна происхождения"),
    ("buyer", "Покупатель"), ("currency", "Валюта"), ("demo_price_usd_t", "Цена, USD/т"),
    ("demo_invoice_amount_usd", "Сумма счёта, USD"),
]

EDITABLE_FIELDS = [
    ("document_number", "Номер документа", "text"),
    ("status", "Статус", "text"),
    ("issue_date", "Дата документа (ГГГГ-ММ-ДД)", "text"),
    ("grade", "Марка", "text"),
    ("batch_number", "Номер партии", "text"),
    ("net_weight_kg", "Масса нетто, кг", "int"),
    ("cargo_gross_weight_kg", "Масса брутто груза, кг", "int"),
    ("packaging_tare_kg", "Масса упаковки, кг", "int"),
    ("bags", "Количество мест", "int"),
    ("net_weight_per_bag_kg", "Масса нетто на место, кг", "int"),
    ("container_number", "Номер контейнера", "text"),
    ("seal_number", "Номер пломбы", "text"),
    ("country_of_origin", "Страна происхождения", "text"),
    ("buyer", "Покупатель", "text"),
    ("demo_price_usd_t", "Цена, USD/т", "int"),
    ("demo_invoice_amount_usd", "Сумма счёта, USD", "int"),
]

SCREEN_LABELS = {
    "home": "Рабочий стол", "registry": "Реестр отправок", "documents": "Документы",
    "validation": "Проверка документов", "dispatch": "Подтверждение отправки",
    "analytics": "Аналитика и отчёты", "profile": "Профиль",
}

ROLE_NAV = {
    "sales_manager": ["home", "registry", "documents", "validation", "profile"],
    "plant_laboratory": ["home", "registry", "documents", "validation", "profile"],
    "logistics_coordinator": ["home", "registry", "documents", "validation", "dispatch", "analytics", "profile"],
    "customs_broker": ["home", "registry", "documents", "validation", "profile"],
    "head_of_rail_logistics": ["home", "registry", "documents", "validation", "analytics", "profile"],
}


def _can_access(role: str, screen: str) -> bool:
    if screen == "card":
        return True
    return screen in ROLE_NAV[role]


def _open_card(shipment_id: str) -> None:
    st.session_state.selected_shipment = shipment_id
    st.session_state.screen = "card"
    st.rerun()


# --------------------------------------------------------------------------
# Login
# --------------------------------------------------------------------------

def render_login(connection: sqlite3.Connection) -> None:
    _, middle, _ = st.columns([1, 1.1, 1])
    with middle:
        st.markdown(
            '<div class="login-brand"><h1>SIBUR Rail Logistics</h1>'
            "<p>Проверка документов перед отправкой</p></div>",
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            st.markdown('<div class="login-title">Вход в систему</div>', unsafe_allow_html=True)
            with st.form("login"):
                username = st.text_input("Логин")
                password = st.text_input("Пароль", type="password")
                submitted = st.form_submit_button("Войти", type="primary", width="stretch")
            if submitted:
                user = auth.authenticate(connection, username.strip(), password)
                if user is None:
                    st.error("Неверный логин или пароль.")
                else:
                    st.session_state.user = user
                    st.session_state.screen = None
                    st.session_state.pop("selected_shipment", None)
                    st.session_state.pop("nav_radio", None)
                    st.rerun()


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------

def _on_nav_change() -> None:
    user = st.session_state.get("user")
    if not user:
        return
    allowed = ROLE_NAV[user["role"]]
    labels = [SCREEN_LABELS[screen] for screen in allowed]
    value = st.session_state.get("nav_radio")
    if value in labels:
        st.session_state.screen = allowed[labels.index(value)]


def _sidebar(user: dict) -> None:
    with st.sidebar:
        st.markdown(
            '<div class="brand"><div class="brand-title">SIBUR</div>'
            '<div class="brand-sub">Rail Logistics</div></div>',
            unsafe_allow_html=True,
        )
        st.divider()

        allowed = ROLE_NAV[user["role"]]
        labels = [SCREEN_LABELS[screen] for screen in allowed]
        current = st.session_state.get("screen")
        index = allowed.index(current) if current in allowed else 0
        st.radio(
            "Разделы", labels, index=index, key="nav_radio",
            on_change=_on_nav_change, label_visibility="collapsed",
        )

        st.divider()
        st.markdown(
            f'<div class="user-block"><div class="user-name">{profile.display_name(user)}</div>'
            f'<div class="user-role">{_label(ROLE_LABELS, user["role"])}</div></div>',
            unsafe_allow_html=True,
        )
        st.write("")
        if st.button("Выйти", width="stretch"):
            for key in ("user", "screen", "selected_shipment", "flash", "nav_radio"):
                st.session_state.pop(key, None)
            st.rerun()


# --------------------------------------------------------------------------
# Shared data helpers
# --------------------------------------------------------------------------

def _status_counts(connection: sqlite3.Connection) -> dict:
    counts = {
        row["validation_status"]: row["c"]
        for row in _rows(
            connection,
            "SELECT validation_status, COUNT(*) AS c FROM shipments GROUP BY validation_status",
        )
    }
    total = sum(counts.values())
    ready = counts.get("ready", 0)
    return {
        "total": total,
        "ready": ready,
        "blocked": counts.get("blocked", 0),
        "ready_pct": round(ready / total * 100, 1) if total else 0.0,
    }


def _recent_events(connection: sqlite3.Connection, limit: int = 10) -> list[dict]:
    """Real recent document edits and validation events from the database.

    Edits come from the ``edits`` table; validation events come from the
    ``findings`` table (``detected_at``). Nothing is invented: when both are
    empty the caller shows a clean Russian empty state.
    """
    events: list[dict] = []

    edits = _rows(
        connection,
        """
        SELECT e.edited_at AS at, e.document_id, e.field_name, e.value_before,
               e.value_after, e.role, d.shipment_id
        FROM edits e LEFT JOIN documents d ON d.document_id = e.document_id
        ORDER BY e.edited_at DESC, e.id DESC LIMIT ?
        """,
        (limit,),
    )
    for row in edits:
        before = row["value_before"] if row["value_before"] is not None else "—"
        after = row["value_after"] if row["value_after"] is not None else "—"
        events.append(
            {
                "at": row["at"],
                "kind": "Правка документа",
                "shipment": row["shipment_id"] or "—",
                "description": (
                    f'{_label(FIELD_LABELS, row["field_name"], row["field_name"])}: '
                    f"{before} → {after}"
                ),
                "role": row["role"],
            }
        )

    findings = _rows(
        connection,
        """
        SELECT detected_at AS at, shipment_id, rule_id, description,
               responsible_role AS role
        FROM findings ORDER BY detected_at DESC, id DESC LIMIT ?
        """,
        (limit,),
    )
    for row in findings:
        events.append(
            {
                "at": row["at"],
                "kind": "Событие проверки",
                "shipment": row["shipment_id"],
                "description": (
                    f'{row["rule_id"]} · '
                    f'{_label(RULE_LABELS, row["rule_id"], row["description"])}'
                ),
                "role": row["role"],
            }
        )

    events.sort(key=lambda item: item["at"] or "", reverse=True)
    return events[:limit]


def _blocked_findings(connection: sqlite3.Connection, role: str | None = None) -> list[dict]:
    """Blocking findings, optionally scoped to the documents a role owns."""
    sql = """
        SELECT f.shipment_id, s.buyer, s.route_id, s.container_number,
               f.document_id, d.document_type, f.rule_id, f.field_name,
               f.expected_value, f.actual_value, f.description,
               f.responsible_role
        FROM findings f
        JOIN shipments s ON s.shipment_id = f.shipment_id
        LEFT JOIN documents d ON d.document_id = f.document_id
        LEFT JOIN document_types dt ON dt.document_type = d.document_type
        WHERE f.severity = 'Block'
    """
    params: tuple = ()
    if role is not None:
        sql += " AND dt.owner_role = ?"
        params = (role,)
    sql += " ORDER BY f.shipment_id, f.rule_id, f.id"
    return _rows(connection, sql, params)


# Human-facing units for numeric finding values.
FIELD_UNITS = {
    "net_weight_kg": "кг",
    "cargo_gross_weight_kg": "кг",
    "packaging_tare_kg": "кг",
    "net_weight_per_bag_kg": "кг",
    "bags": "мест",
    "invoice_amount_usd_demo": "USD",
    "demo_invoice_amount_usd": "USD",
    "demo_price_usd_t": "USD/т",
}

# Internal technical expressions that must never reach the interface.
FINDING_VALUE_TEXT = {
    "gross >= net": "Масса брутто должна быть не меньше массы нетто",
    "valid ISO 6346 container number": "Номер по формату ISO 6346 с корректной контрольной цифрой",
    "missing": "отсутствует",
    "Approved (demo)": "Согласован (демо)",
    "Draft (demo)": "Черновик (демо)",
}


def _format_finding_value(field_name: str | None, value: object) -> str:
    """Readable Russian value: spaced thousands, units, no internal expressions."""
    if value is None:
        return "—"
    text = str(value).strip()
    if text == "":
        return "—"
    if text in FINDING_VALUE_TEXT:
        return FINDING_VALUE_TEXT[text]
    if text in DOC_TYPE_LABELS:
        return DOC_TYPE_LABELS[text]
    unit = FIELD_UNITS.get(field_name or "")
    try:
        number: float | int = int(text)
    except ValueError:
        try:
            number = float(text)
        except ValueError:
            return text
        if not float(number).is_integer():
            formatted = f"{number:,.2f}".replace(",", " ").replace(".", ",")
            return f"{formatted} {unit}" if unit else formatted
        number = int(number)
    formatted = f"{int(number):,}".replace(",", " ")
    return f"{formatted} {unit}" if unit else formatted


def _plural_ru(count: int, forms: tuple[str, str, str]) -> str:
    """Pick the correct Russian plural form for a count."""
    remainder = abs(count) % 100
    if 11 <= remainder <= 14:
        return forms[2]
    remainder %= 10
    if remainder == 1:
        return forms[0]
    if 2 <= remainder <= 4:
        return forms[1]
    return forms[2]


def _findings_table(rows: list[dict]) -> str:
    """One compact row per finding with Russian labels and no repeated captions."""
    head = (
        "<thead><tr>"
        "<th>Код</th><th>Проверка</th><th>Документ</th>"
        "<th>Поле</th><th>Ожидается</th><th>Фактическое значение</th>"
        "</tr></thead>"
    )
    body = []
    for item in rows:
        check = _label(RULE_LABELS, item["rule_id"], item["description"])
        doc = _label(DOC_TYPE_LABELS, item["document_type"], item["document_type"] or "—")
        field = _label(FIELD_LABELS, item["field_name"], item["field_name"] or "—")
        expected = _format_finding_value(item["field_name"], item["expected_value"])
        actual = _format_finding_value(item["field_name"], item["actual_value"])
        body.append(
            "<tr>"
            f'<td class="rule">{html.escape(str(item["rule_id"]))}</td>'
            f"<td>{html.escape(check)}</td>"
            f"<td>{html.escape(doc)}</td>"
            f"<td>{html.escape(field)}</td>"
            f'<td class="exp">{html.escape(expected)}</td>'
            f'<td class="act">{html.escape(actual)}</td>'
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table class="findings">'
        f"{head}<tbody>{''.join(body)}</tbody></table></div>"
    )


def _render_task_cards(connection, role: str | None, empty_text: str) -> None:
    """Blocked shipments as compact, scannable cards with a findings table."""
    rows = _blocked_findings(connection, role)
    if not rows:
        st.markdown(f'<div class="empty-state">{empty_text}</div>', unsafe_allow_html=True)
        return

    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["shipment_id"], []).append(row)

    for shipment_id, items in groups.items():
        head = items[0]
        meta_parts = [head["buyer"]] if head["buyer"] else []
        if head["route_id"]:
            meta_parts.append(f'маршрут {head["route_id"]}')
        if head["container_number"]:
            meta_parts.append(f'контейнер {head["container_number"]}')
        count = len(items)
        with st.container(border=True):
            st.markdown(
                '<div class="task-head">'
                "<div>"
                f'<div class="task-title">{html.escape(shipment_id)}'
                '<span class="task-status">Заблокирована</span></div>'
                f'<div class="task-meta">{html.escape(" · ".join(meta_parts))}</div>'
                "</div>"
                f'<div class="task-count">{count} '
                f'{_plural_ru(count, ("несоответствие", "несоответствия", "несоответствий"))}</div>'
                "</div>",
                unsafe_allow_html=True,
            )
            st.markdown(_findings_table(items), unsafe_allow_html=True)
            with st.container(
                key=f"task_actions_{role or 'all'}_{shipment_id}",
                horizontal=True, gap="small",
            ):
                if st.button(shipment_id, key=f"id-{role or 'all'}-{shipment_id}"):
                    _open_card(shipment_id)
                if st.button(
                    "Открыть карточку отправки",
                    key=f"open-{role or 'all'}-{shipment_id}",
                    type="primary",
                ):
                    _open_card(shipment_id)


# --------------------------------------------------------------------------
# Рабочий стол
# --------------------------------------------------------------------------

def _quick_actions(connection, user) -> None:
    st.subheader("Быстрые действия")
    role = user["role"]
    allowed = ROLE_NAV[role]
    actions: list[tuple[str, str]] = []
    if "registry" in allowed:
        actions.append(("Открыть реестр отправок", "registry"))
    if "documents" in allowed:
        actions.append(("Перейти к документам", "documents"))
    if "validation" in allowed:
        actions.append(("Открыть проверку документов", "validation"))
    if "dispatch" in allowed:
        actions.append(("Подтверждение отправки", "dispatch"))
    if "analytics" in allowed:
        actions.append(("Аналитика и отчёты", "analytics"))

    columns = st.columns(len(actions))
    for column, (label, screen) in zip(columns, actions):
        if column.button(label, key=f"quick-{screen}", width="stretch"):
            st.session_state.screen = screen
            st.rerun()


def render_home(connection: sqlite3.Connection, user: dict) -> None:
    role = user["role"]
    st.title("Рабочий стол")
    st.markdown(
        f'<div class="page-sub">Добро пожаловать, {profile.display_name(user)}. '
        f'Роль: {_label(ROLE_LABELS, role)}.</div>',
        unsafe_allow_html=True,
    )

    counts = _status_counts(connection)
    _kpi_cards(
        [
            ("Всего отправок", counts["total"], "accent"),
            ("Готовы к отправке", counts["ready"], "ready"),
            ("Требуют исправления", counts["blocked"], "blocked"),
            ("Доля готовых, %", counts["ready_pct"], ""),
        ]
    )

    _readiness_chart(counts["ready"], counts["blocked"])

    st.subheader("Мои задачи")
    if role == "head_of_rail_logistics":
        st.caption("Оперативная сводка (только чтение).")
        routes = _rows(
            connection,
            """
            SELECT s.route_id, COUNT(*) AS total,
                   SUM(CASE WHEN s.validation_status='ready' THEN 1 ELSE 0 END) AS ready,
                   SUM(CASE WHEN s.validation_status='blocked' THEN 1 ELSE 0 END) AS blocked
            FROM shipments s GROUP BY s.route_id ORDER BY s.route_id
            """,
        )
        st.dataframe(
            [
                {"Маршрут": r["route_id"], "Всего": r["total"],
                 "Готовы к отправке": r["ready"], "Требуют исправления": r["blocked"]}
                for r in routes
            ],
            width="stretch", hide_index=True,
        )
        _render_task_cards(connection, None, "Заблокированных отправок нет.")
    elif role == "logistics_coordinator":
        _render_task_cards(connection, None, "Заблокированных отправок нет.")
    else:
        _render_task_cards(connection, role, "Документов, требующих внимания, нет.")

    _quick_actions(connection, user)

    st.subheader("Последние изменения")
    events = _recent_events(connection)
    if events:
        st.dataframe(
            [
                {
                    "Время": event["at"],
                    "Тип": event["kind"],
                    "Отправка": event["shipment"],
                    "Описание": event["description"],
                    "Роль": _label(ROLE_LABELS, event["role"], event["role"] or "—"),
                }
                for event in events
            ],
            width="stretch", hide_index=True,
        )
    else:
        st.markdown(
            '<div class="empty-state">Последних изменений и событий проверки пока нет.</div>',
            unsafe_allow_html=True,
        )


# --------------------------------------------------------------------------
# Реестр отправок
# --------------------------------------------------------------------------

def _registry_rows(connection: sqlite3.Connection) -> list[dict]:
    return _rows(
        connection,
        """
        SELECT s.shipment_id, s.container_number, s.batch_number, s.buyer,
               s.route_id, s.validation_status, s.dispatch_status,
               r.destination_country, r.destination_city,
               (SELECT COUNT(*) FROM documents d
                WHERE d.shipment_id = s.shipment_id AND d.is_current = 1) AS doc_count
        FROM shipments s
        LEFT JOIN routes r ON r.route_id = s.route_id
        ORDER BY s.shipment_id
        """,
    )


REGISTRY_PAGE_SIZE = 10
# Exactly six columns with explicit pixel widths so every column stays visible
# and aligned, regardless of the viewport. Built inside ``render_registry`` so
# the column config objects are created during a Streamlit script run.


def _clear_registry_filters() -> None:
    for key in ("reg_search", "reg_status", "reg_route", "reg_buyer", "reg_sort", "reg_asc"):
        st.session_state.pop(key, None)
    st.session_state.reg_page = 1


def render_registry(connection: sqlite3.Connection, user: dict) -> None:
    rows = _registry_rows(connection)
    total_all = len(rows)

    st.title("Реестр отправок")
    st.markdown(
        '<div class="page-sub">Поиск, фильтрация и доступ к карточкам отправок</div>',
        unsafe_allow_html=True,
    )

    query = st.text_input(
        "Поиск по номеру отправки, контейнеру, покупателю или партии", key="reg_search"
    ).strip().lower()

    status_col, route_col, buyer_col, clear_col = st.columns([1, 1, 1, 0.8])
    status_filter = status_col.multiselect(
        "Статус проверки", ["ready", "blocked"],
        format_func=lambda v: _label(VALIDATION_LABELS, v), key="reg_status",
    )
    route_options = sorted({row["route_id"] for row in rows if row["route_id"]})
    route_filter = route_col.selectbox("Маршрут", ["Все"] + route_options, key="reg_route")
    buyer_options = sorted({row["buyer"] for row in rows if row["buyer"]})
    buyer_filter = buyer_col.selectbox("Покупатель", ["Все"] + buyer_options, key="reg_buyer")
    clear_col.write("")
    clear_col.button("Сбросить фильтры", on_click=_clear_registry_filters, width="stretch")

    def matches(row: dict) -> bool:
        if status_filter and row["validation_status"] not in status_filter:
            return False
        if route_filter != "Все" and row["route_id"] != route_filter:
            return False
        if buyer_filter != "Все" and row["buyer"] != buyer_filter:
            return False
        if query:
            haystack = " ".join(
                str(row[key] or "")
                for key in ("shipment_id", "container_number", "buyer", "batch_number")
            ).lower()
            if query not in haystack:
                return False
        return True

    filtered = [row for row in rows if matches(row)]

    sort_labels = {
        "Номер отправки": "shipment_id",
        "Покупатель": "buyer",
        "Статус проверки": "validation_status",
    }
    sort_col, asc_col, _spacer = st.columns([1, 1, 2])
    sort_key = sort_col.selectbox("Сортировка", list(sort_labels), key="reg_sort")
    ascending = asc_col.checkbox("По возрастанию", value=True, key="reg_asc")
    filtered.sort(key=lambda r: (r[sort_labels[sort_key]] or ""), reverse=not ascending)

    total_pages = max(1, math.ceil(len(filtered) / REGISTRY_PAGE_SIZE))
    page = min(max(1, st.session_state.get("reg_page", 1)), total_pages)
    st.session_state.reg_page = page
    start = (page - 1) * REGISTRY_PAGE_SIZE
    page_rows = filtered[start:start + REGISTRY_PAGE_SIZE]
    shown = len(page_rows)

    st.markdown(
        f'<div class="reg-summary">Всего отправок: {total_all} · '
        f'Показано {shown} из {len(filtered)} · Страница {page} из {total_pages}</div>',
        unsafe_allow_html=True,
    )

    if not filtered:
        st.info("Ничего не найдено.")
        return

    # A real, structured data grid (glide-data-grid canvas): six fixed-width
    # columns, consistent row heights, no overlap or broken wrapping, and
    # built-in horizontal scrolling when the viewport is narrow. This replaces
    # the previous st.columns()/st.button() grid, whose per-cell layout could
    # never be aligned reliably with CSS.
    frame = pd.DataFrame(
        [
            {
                "Номер отправки": row["shipment_id"],
                "Контейнер": row["container_number"] or "—",
                "Покупатель": row["buyer"] or "—",
                "Маршрут": row["route_id"] or "—",
                "Количество документов": row["doc_count"],
                "Статус проверки": (
                    "Готова" if row["validation_status"] == "ready" else "Заблокирована"
                ),
            }
            for row in page_rows
        ]
    )

    # The widget key changes with the page and with a nonce so a selection is
    # never replayed: returning from a card does not immediately reopen it.
    nonce = st.session_state.get("reg_table_nonce", 0)
    event = st.dataframe(
        frame.style.map(_registry_status_style, subset=["Статус проверки"]),
        width="stretch",
        hide_index=True,
        on_select="rerun",
        # Cell selection: a click on ANY cell of a row (i.e. anywhere on the
        # row) fires the event, and no row-selection checkbox column appears.
        selection_mode="single-cell",
        column_config={
            "Номер отправки": st.column_config.TextColumn("Номер отправки", width=120),
            "Контейнер": st.column_config.TextColumn("Контейнер", width=140),
            "Покупатель": st.column_config.TextColumn("Покупатель", width=150),
            "Маршрут": st.column_config.TextColumn("Маршрут", width=80),
            "Количество документов": st.column_config.NumberColumn(
                "Количество документов", width=160
            ),
            "Статус проверки": st.column_config.TextColumn("Статус проверки", width=130),
        },
        key=f"registry_table_{nonce}_{page}",
    )

    cells = event.selection.cells if event and event.selection else []
    if cells:
        row_index = cells[0][0]
        if 0 <= row_index < len(page_rows):
            st.session_state.reg_table_nonce = nonce + 1
            _open_card(page_rows[row_index]["shipment_id"])

    nav = st.columns([1, 3, 1])
    if nav[0].button("← Назад", disabled=page <= 1, width="stretch"):
        st.session_state.reg_page = page - 1
        st.rerun()
    nav[1].markdown(
        f'<div style="text-align:center;" class="muted">Страница {page} из {total_pages}</div>',
        unsafe_allow_html=True,
    )
    if nav[2].button("Вперёд →", disabled=page >= total_pages, width="stretch"):
        st.session_state.reg_page = page + 1
        st.rerun()

    st.markdown(
        '<div class="muted">Нажмите на любую строку, чтобы открыть карточку отправки.</div>',
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------
# Shipment card
# --------------------------------------------------------------------------

def _shipment(connection: sqlite3.Connection, shipment_id: str) -> dict | None:
    row = connection.execute(
        """
        SELECT s.*, b.grade, r.departure_station, r.via, r.destination_country,
               r.destination_city, r.transport
        FROM shipments s
        LEFT JOIN batches b ON b.batch_number = s.batch_number
        LEFT JOIN routes r ON r.route_id = s.route_id
        WHERE s.shipment_id = ?
        """,
        (shipment_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def _current_documents(connection: sqlite3.Connection, shipment_id: str) -> list[dict]:
    return _rows(
        connection,
        """
        SELECT d.*, dt.owner_role, dt.editable
        FROM documents d JOIN document_types dt ON dt.document_type = d.document_type
        WHERE d.shipment_id = ? AND d.is_current = 1 ORDER BY d.document_id
        """,
        (shipment_id,),
    )


def _parse_value(raw: str, kind: str):
    raw = raw.strip()
    if raw == "":
        return None
    if kind == "int":
        return int(float(raw))
    return raw


def _render_edit_form(connection: sqlite3.Connection, user: dict, document: dict) -> None:
    form_key = f"edit-{document['document_id']}"
    with st.form(form_key):
        inputs = {}
        for field, label, kind in EDITABLE_FIELDS:
            current = document[field]
            inputs[field] = st.text_input(
                label, value="" if current is None else str(current), key=f"{form_key}-{field}"
            )
        reason = st.text_input("Причина изменения", key=f"{form_key}-reason")
        submitted = st.form_submit_button("Сохранить и перепроверить", type="primary")
    if not submitted:
        return
    if not reason.strip():
        st.error("Укажите причину изменения.")
        return

    changes = []
    for field, _, kind in EDITABLE_FIELDS:
        try:
            new_value = _parse_value(inputs[field], kind)
        except ValueError:
            st.error(f"Поле «{_label(FIELD_LABELS, field, field)}»: ожидается число.")
            return
        if new_value != document[field]:
            changes.append((field, document[field], new_value))
    if not changes:
        st.info("Изменений нет.")
        return

    now = datetime.now(timezone.utc).isoformat()
    try:
        with connection:
            for field, _, new_value in changes:
                connection.execute(
                    f"UPDATE documents SET {field} = ? WHERE document_id = ?",
                    (new_value, document["document_id"]),
                )
            connection.executemany(
                """
                INSERT INTO edits (document_id, field_name, value_before, value_after,
                                   role, reason, edited_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (document["document_id"], field,
                     None if old is None else str(old), None if new is None else str(new),
                     user["role"], reason.strip(), now)
                    for field, old, new in changes
                ],
            )
    except sqlite3.IntegrityError as error:
        st.error(f"Не удалось сохранить: {error}")
        return

    validation.run_validation(connection, [document["shipment_id"]])
    status = connection.execute(
        "SELECT validation_status FROM shipments WHERE shipment_id = ?",
        (document["shipment_id"],),
    ).fetchone()[0]
    st.session_state.flash = (
        f"Документ сохранён, проверка выполнена повторно. Статус: "
        f"{_label(VALIDATION_LABELS, status)}."
    )
    st.rerun()


def _confirm_dispatch(connection: sqlite3.Connection, shipment_id: str, role: str) -> None:
    try:
        dispatch.confirm_dispatch(connection, shipment_id, role)
    except dispatch.DispatchError as error:
        st.error(str(error))
        return
    st.session_state.flash = f"Отправка {shipment_id} подтверждена."
    st.rerun()


def render_card(connection: sqlite3.Connection, user: dict) -> None:
    shipment_id = st.session_state.get("selected_shipment")
    if not shipment_id:
        st.info("Выберите отправку в реестре.")
        if st.button("Перейти в реестр"):
            st.session_state.screen = "registry"
            st.rerun()
        return
    shipment = _shipment(connection, shipment_id)
    if shipment is None:
        st.error("Отправка не найдена.")
        return

    title_col, back_col = st.columns([4, 1])
    title_col.markdown(
        f'<h1 style="margin-bottom:0;">Карточка отправки {shipment_id}</h1>'
        f'<div style="margin-top:6px;">'
        f'{_badge(_label(VALIDATION_LABELS, shipment["validation_status"]), _validation_tone(shipment["validation_status"]))}'
        f'</div>',
        unsafe_allow_html=True,
    )
    with back_col:
        st.write("")
        if st.button("← К реестру", width="stretch"):
            st.session_state.screen = "registry"
            st.rerun()

    st.write("")
    _kpi_cards(
        [
            ("Проверка", _label(VALIDATION_LABELS, shipment["validation_status"]), _validation_tone(shipment["validation_status"])),
            ("Статус отправки", _label(DISPATCH_LABELS, shipment["dispatch_status"]), ""),
            ("Масса нетто, кг", shipment["net_weight_kg"], "accent"),
        ]
    )

    st.subheader("Информация об отправке")
    _info_card(
        [
            ("Покупатель", shipment["buyer"]), ("Марка", shipment["grade"]),
            ("Партия", shipment["batch_number"]), ("Маршрут", shipment["route_id"]),
            ("Станция отправления", shipment["departure_station"]),
            ("Направление", " ".join(part for part in (shipment["destination_country"], shipment["destination_city"]) if part)),
            ("Контейнер", shipment["container_number"]), ("Пломба", shipment["seal_number"]),
            ("Плановая отправка", shipment["planned_dispatch"]), ("Мест", shipment["bags"]),
            ("Масса брутто, кг", shipment["cargo_gross_weight_kg"]),
        ]
    )

    documents = _current_documents(connection, shipment_id)
    st.subheader("Текущие документы")
    st.dataframe(
        [
            {
                "Документ": _label(DOC_TYPE_LABELS, doc["document_type"], doc["document_type"]),
                "Номер": doc["document_number"], "Статус": doc["status"],
                "Владелец": _label(ROLE_LABELS, doc["owner_role"], "—"),
                "Редактируемый": "Да" if doc["editable"] else "Нет",
            }
            for doc in documents
        ],
        width="stretch", hide_index=True,
    )

    st.subheader("Результаты проверки")
    findings = _rows(connection, "SELECT * FROM findings WHERE shipment_id = ? ORDER BY rule_id, id", (shipment_id,))
    if not findings:
        st.success("Несоответствий не найдено. Отправка готова.")
    else:
        frame = pd.DataFrame(
            [
                {
                    "Правило": f["rule_id"], "Проверка": _label(RULE_LABELS, f["rule_id"], f["description"]),
                    "Документ": f["document_id"],
                    "Поле": _label(FIELD_LABELS, f["field_name"], f["field_name"] or "—"),
                    "Ожидается": f["expected_value"], "Факт": f["actual_value"],
                    "Важность": _label(SEVERITY_LABELS, f["severity"], f["severity"]),
                    "Ответственный": _label(ROLE_LABELS, f["responsible_role"], "—"),
                }
                for f in findings
            ]
        )
        st.dataframe(
            frame.style.map(lambda v: "color:#B93A3A;font-weight:600;" if v == "Блокирующая" else "", subset=["Важность"]),
            width="stretch", hide_index=True,
        )

    owned = [doc for doc in documents if doc["owner_role"] == user["role"] and doc["editable"] == 1]
    if owned:
        st.subheader("Редактирование моих документов")
        st.markdown('<div class="muted">Изменения сохраняются с историей, после чего проверка выполняется повторно.</div>', unsafe_allow_html=True)
        for document in owned:
            title = _label(DOC_TYPE_LABELS, document["document_type"], document["document_type"])
            with st.expander(f"{title} — {document['document_number']}"):
                _render_edit_form(connection, user, document)
    else:
        st.caption("Нет документов, доступных для редактирования вашей ролью.")

    st.divider()
    if shipment["validation_status"] == "blocked":
        st.warning("Отправка заблокирована: " + "; ".join(dispatch.dispatch_blockers(connection, shipment_id)))
    if (user["role"] == "logistics_coordinator" and shipment["validation_status"] == "ready"
            and shipment["dispatch_status"] == "in_progress"):
        if st.button("Подтвердить отправку", type="primary"):
            _confirm_dispatch(connection, shipment_id, user["role"])


# --------------------------------------------------------------------------
# Документы
# --------------------------------------------------------------------------

def _document_rows(connection: sqlite3.Connection) -> list[dict]:
    edits_map = {
        row["document_id"]: row["last_edit"]
        for row in connection.execute(
            "SELECT document_id, MAX(edited_at) AS last_edit FROM edits GROUP BY document_id"
        )
    }
    rows = _rows(
        connection,
        """
        SELECT d.*, dt.owner_role, dt.editable
        FROM documents d JOIN document_types dt ON dt.document_type = d.document_type
        ORDER BY d.shipment_id, d.document_type
        """,
    )
    for row in rows:
        row["last_edit"] = edits_map.get(row["document_id"])
    return rows


def _render_document_detail(connection: sqlite3.Connection, user: dict, document: dict) -> None:
    st.subheader(f"Документ {document['document_id']}")
    _info_card(
        [(label, document[field] if document[field] is not None else "—")
         for field, label in DOC_FIELD_ORDER]
        + [("Текущая версия", "Да" if document["is_current"] else "Нет"),
           ("Владелец", _label(ROLE_LABELS, document["owner_role"], "—"))]
    )

    st.markdown("**История изменений**")
    history = _rows(
        connection,
        "SELECT * FROM edits WHERE document_id = ? ORDER BY edited_at DESC, id DESC",
        (document["document_id"],),
    )
    if history:
        st.dataframe(
            [
                {
                    "Время": row["edited_at"], "Поле": _label(FIELD_LABELS, row["field_name"], row["field_name"]),
                    "Было": row["value_before"], "Стало": row["value_after"],
                    "Роль": _label(ROLE_LABELS, row["role"], row["role"]), "Причина": row["reason"],
                }
                for row in history
            ],
            width="stretch", hide_index=True,
        )
    else:
        st.info("История изменений пуста.")

    if document["owner_role"] == user["role"] and document["editable"] == 1:
        st.markdown("**Редактирование**")
        with st.expander("Изменить документ"):
            _render_edit_form(connection, user, document)
    else:
        st.caption("Документ доступен только для чтения для вашей роли.")


def render_documents(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Документы")
    st.markdown(
        '<div class="page-sub">Центральный реестр документов по всем отправкам</div>',
        unsafe_allow_html=True,
    )

    rows = _document_rows(connection)
    col1, col2, col3, col4, col5 = st.columns(5)
    type_filter = col1.selectbox("Тип документа", ["Все"] + list(DOC_TYPE_LABELS.values()))
    shipment_filter = col2.selectbox("Отправка", ["Все"] + sorted({r["shipment_id"] for r in rows}))
    status_filter = col3.selectbox("Статус", ["Все"] + sorted({r["status"] for r in rows if r["status"]}))
    role_filter = col4.selectbox(
        "Ответственная роль",
        ["Все"] + sorted({_label(ROLE_LABELS, r["owner_role"], "—") for r in rows}),
    )
    current_filter = col5.selectbox("Версия", ["Все", "Текущие", "Неактуальные"])

    def matches(row: dict) -> bool:
        if type_filter != "Все" and _label(DOC_TYPE_LABELS, row["document_type"], row["document_type"]) != type_filter:
            return False
        if shipment_filter != "Все" and row["shipment_id"] != shipment_filter:
            return False
        if status_filter != "Все" and row["status"] != status_filter:
            return False
        if role_filter != "Все" and _label(ROLE_LABELS, row["owner_role"], "—") != role_filter:
            return False
        if current_filter == "Текущие" and not row["is_current"]:
            return False
        if current_filter == "Неактуальные" and row["is_current"]:
            return False
        return True

    filtered = [row for row in rows if matches(row)]
    st.caption(f"Найдено документов: {len(filtered)} из {len(rows)}")
    if not filtered:
        st.info("Ничего не найдено.")
        return

    display = [
        {
            "Тип документа": _label(DOC_TYPE_LABELS, row["document_type"], row["document_type"]),
            "Отправка": row["shipment_id"],
            "Версия": row["version"],
            "Текущая": "Текущая" if row["is_current"] else "Неактуальная",
            "Статус": row["status"],
            "Ответственная роль": _label(ROLE_LABELS, row["owner_role"], "—"),
            "Последнее изменение": row["last_edit"] or "—",
        }
        for row in filtered
    ]
    event = st.dataframe(
        _status_styler(pd.DataFrame(display), ["Текущая"]),
        width="stretch", hide_index=True, on_select="rerun",
        selection_mode="single-row", key="documents",
    )
    selected = event.selection.rows if event and event.selection else []
    if selected:
        st.session_state.doc_selected = filtered[selected[0]]["document_id"]

    st.markdown('<div class="muted">Нажмите на строку, чтобы открыть документ.</div>', unsafe_allow_html=True)
    doc_ids = [row["document_id"] for row in filtered]
    default_id = st.session_state.get("doc_selected")
    manual = st.selectbox(
        "Или выберите документ", doc_ids,
        index=doc_ids.index(default_id) if default_id in doc_ids else 0,
    )
    if st.button("Открыть документ", type="primary"):
        st.session_state.doc_selected = manual

    chosen_id = st.session_state.get("doc_selected")
    chosen = next((row for row in rows if row["document_id"] == chosen_id), None)
    if chosen is not None:
        st.divider()
        _render_document_detail(connection, user, chosen)


# --------------------------------------------------------------------------
# Проверка документов
# --------------------------------------------------------------------------

def render_validation(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Проверка документов")
    st.markdown(
        '<div class="page-sub">Правила проверки и результаты по всем отправкам</div>',
        unsafe_allow_html=True,
    )

    if user["role"] == "logistics_coordinator":
        if st.button("Проверить все отправки", type="primary"):
            validation.run_validation(connection)
            st.session_state.flash = "Проверка выполнена для всех отправок."
            st.rerun()

    counts = _status_counts(connection)
    rules = _rows(connection, "SELECT * FROM rules ORDER BY rule_id")
    findings_total = connection.execute("SELECT COUNT(*) FROM findings").fetchone()[0]
    _kpi_cards(
        [
            ("Правил проверки", len(rules), "accent"),
            ("Готовы к отправке", counts["ready"], "ready"),
            ("Заблокировано", counts["blocked"], "blocked"),
            ("Несоответствий", findings_total, ""),
        ]
    )

    st.subheader("Правила проверки")
    st.dataframe(
        [
            {
                "Код": rule["rule_id"],
                "Описание": _label(RULE_LABELS, rule["rule_id"], rule["check_name"]),
                "Проверяемое поле": _label(FIELD_LABELS, RULE_FIELDS.get(rule["rule_id"]), "—"),
                "Важность": _label(SEVERITY_LABELS, rule["severity"], rule["severity"]),
            }
            for rule in rules
        ],
        width="stretch", hide_index=True,
    )

    st.subheader("Результаты проверки")
    findings = _rows(
        connection,
        """
        SELECT f.shipment_id, f.rule_id, d.document_type, f.description,
               f.responsible_role, f.detected_at, s.validation_status
        FROM findings f
        JOIN shipments s ON s.shipment_id = f.shipment_id
        LEFT JOIN documents d ON d.document_id = f.document_id
        ORDER BY f.shipment_id, f.rule_id
        """,
    )
    col1, col2, col3, col4 = st.columns(4)
    f_shipment = col1.selectbox("Отправка", ["Все"] + sorted({f["shipment_id"] for f in findings}))
    f_rule = col2.selectbox("Правило", ["Все"] + sorted({f["rule_id"] for f in findings}))
    f_type = col3.selectbox(
        "Тип документа", ["Все"] + sorted({_label(DOC_TYPE_LABELS, f["document_type"], "—") for f in findings})
    )
    f_status = col4.selectbox("Статус отправки", ["Все", "ready", "blocked"],
                              format_func=lambda v: _label(VALIDATION_LABELS, v) if v != "Все" else "Все")

    def match(row: dict) -> bool:
        if f_shipment != "Все" and row["shipment_id"] != f_shipment:
            return False
        if f_rule != "Все" and row["rule_id"] != f_rule:
            return False
        if f_type != "Все" and _label(DOC_TYPE_LABELS, row["document_type"], "—") != f_type:
            return False
        if f_status != "Все" and row["validation_status"] != f_status:
            return False
        return True

    shown = [row for row in findings if match(row)]
    if shown:
        st.dataframe(
            [
                {
                    "Отправка": row["shipment_id"], "Правило": row["rule_id"],
                    "Тип документа": _label(DOC_TYPE_LABELS, row["document_type"], "—"),
                    "Описание": _label(RULE_LABELS, row["rule_id"], row["description"]),
                    "Ответственная роль": _label(ROLE_LABELS, row["responsible_role"], "—"),
                    "Дата обнаружения": row["detected_at"],
                }
                for row in shown
            ],
            width="stretch", hide_index=True,
        )
    else:
        st.info("Несоответствий по заданным фильтрам нет.")


# --------------------------------------------------------------------------
# Подтверждение отправки
# --------------------------------------------------------------------------

def render_dispatch(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Подтверждение отправки")
    st.markdown(
        '<div class="page-sub">Подтвердить отправку может только координатор логистики</div>',
        unsafe_allow_html=True,
    )

    ready = _rows(
        connection,
        """
        SELECT s.shipment_id, s.buyer, s.container_number, s.route_id, s.planned_dispatch,
               s.validation_status
        FROM shipments s
        WHERE s.validation_status = 'ready' AND s.dispatch_status = 'in_progress'
        ORDER BY s.shipment_id
        """,
    )
    blocked = _rows(
        connection,
        """
        SELECT s.shipment_id, s.buyer, s.container_number, s.route_id, s.validation_status
        FROM shipments s
        WHERE s.validation_status = 'blocked' AND s.dispatch_status = 'in_progress'
        ORDER BY s.shipment_id
        """,
    )

    st.subheader("Готовы к отправке")
    if not ready:
        st.info("Нет отправок, готовых к подтверждению.")
    for row in ready:
        with st.expander(f"{row['shipment_id']} — {row['buyer']}"):
            _info_card(
                [
                    ("Контейнер", row["container_number"]), ("Маршрут", row["route_id"]),
                    ("Плановая отправка", row["planned_dispatch"]),
                    ("Проверка", _label(VALIDATION_LABELS, row["validation_status"])),
                ]
            )
            st.caption("Несоответствий нет. Подтверждение необратимо.")
            if st.checkbox("Подтверждаю отправку", key=f"ack-{row['shipment_id']}"):
                if st.button("Подтвердить отправку", key=f"confirm-{row['shipment_id']}", type="primary"):
                    _confirm_dispatch(connection, row["shipment_id"], user["role"])

    st.subheader("Заблокированы")
    if not blocked:
        st.info("Заблокированных отправок нет.")
    for row in blocked:
        blockers = dispatch.dispatch_blockers(connection, row["shipment_id"])
        st.error(
            f"{row['shipment_id']} — {row['buyer']} · контейнер {row['container_number']} · "
            f"маршрут {row['route_id']}: " + "; ".join(blockers)
        )


# --------------------------------------------------------------------------
# Аналитика и отчёты
# --------------------------------------------------------------------------

def render_analytics(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Аналитика и отчёты")
    st.markdown(
        '<div class="page-sub">Показатели рассчитаны по фактическим данным базы. Режим только для чтения.</div>',
        unsafe_allow_html=True,
    )

    counts = _status_counts(connection)
    _kpi_cards(
        [
            ("Всего отправок", counts["total"], "accent"),
            ("Готовы к отправке", counts["ready"], "ready"),
            ("Требуют исправления", counts["blocked"], "blocked"),
            ("Доля готовых, %", counts["ready_pct"], ""),
        ]
    )

    st.subheader("Отправки по маршрутам")
    routes = _rows(
        connection,
        """
        SELECT s.route_id, COUNT(*) AS total,
               SUM(CASE WHEN s.validation_status='ready' THEN 1 ELSE 0 END) AS ready,
               SUM(CASE WHEN s.validation_status='blocked' THEN 1 ELSE 0 END) AS blocked
        FROM shipments s GROUP BY s.route_id ORDER BY s.route_id
        """,
    )
    if routes:
        st.bar_chart(pd.DataFrame(
            {"Готовы": [r["ready"] for r in routes], "Заблокированы": [r["blocked"] for r in routes]},
            index=[r["route_id"] for r in routes],
        ))
        st.dataframe(
            [{"Маршрут": r["route_id"], "Всего": r["total"], "Готовы к отправке": r["ready"],
              "Требуют исправления": r["blocked"]} for r in routes],
            width="stretch", hide_index=True,
        )

    st.subheader("Несоответствия по правилам")
    by_rule = _rows(
        connection,
        "SELECT rule_id, COUNT(*) AS c FROM findings GROUP BY rule_id ORDER BY c DESC, rule_id",
    )
    if by_rule:
        st.bar_chart(pd.DataFrame({"Несоответствия": [r["c"] for r in by_rule]}, index=[r["rule_id"] for r in by_rule]))
        st.dataframe(
            [{"Правило": r["rule_id"], "Проверка": _label(RULE_LABELS, r["rule_id"]), "Количество": r["c"]} for r in by_rule],
            width="stretch", hide_index=True,
        )
    else:
        st.info("Несоответствий нет.")

    st.subheader("Наиболее проблемные отправки")
    problematic = _rows(
        connection,
        "SELECT shipment_id, COUNT(*) AS c FROM findings GROUP BY shipment_id ORDER BY c DESC, shipment_id LIMIT 10",
    )
    if problematic:
        st.dataframe(
            [{"Отправка": r["shipment_id"], "Несоответствий": r["c"]} for r in problematic],
            width="stretch", hide_index=True,
        )
    else:
        st.info("Данных нет.")

    st.subheader("Несоответствия по ответственным ролям")
    by_role = _rows(
        connection,
        "SELECT responsible_role, COUNT(*) AS c FROM findings GROUP BY responsible_role ORDER BY c DESC",
    )
    if by_role:
        st.dataframe(
            [{"Роль": _label(ROLE_LABELS, r["responsible_role"], "—"), "Несоответствий": r["c"]} for r in by_role],
            width="stretch", hide_index=True,
        )
    else:
        st.info("Данных нет.")

    st.subheader("Тарифы на хранение контейнеров")
    st.dataframe(
        [
            {"Услуга": row["service"], "Контейнер": row["container_size"],
             "Включённых дней": row["included_storage_days"],
             "Ставка, ₽/контейнер/день": row["rate_rub_per_container_day"],
             "НДС": "Да" if row["vat_included"] else "Нет"}
            for row in _rows(connection, "SELECT * FROM tariffs ORDER BY tariff_id")
        ],
        width="stretch", hide_index=True,
    )

    st.subheader("Примеры расчёта стоимости хранения")
    st.dataframe(
        [
            {"Пример": row["example_id"], "Описание": row["description"],
             "Оплачиваемых дней": row["chargeable_days"], "Ставка, ₽/день": row["rate_rub_per_day"],
             "Доп. стоимость, ₽": row["additional_storage_cost_rub"]}
            for row in _rows(connection, "SELECT * FROM cost_examples ORDER BY example_id")
        ],
        width="stretch", hide_index=True,
    )


# --------------------------------------------------------------------------
# Профиль
# --------------------------------------------------------------------------

def render_profile(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Профиль")
    st.markdown('<div class="page-sub">Данные учётной записи</div>', unsafe_allow_html=True)

    _info_card(
        [
            ("Имя сотрудника", profile.display_name(user)),
            ("Логин", user["username"]),
            ("Роль", _label(ROLE_LABELS, user["role"])),
        ]
    )
    st.caption("Роль назначается администратором и не может быть изменена в интерфейсе.")

    st.subheader("Имя сотрудника")
    with st.form("profile-name"):
        new_name = st.text_input("Отображаемое имя", value="" if user["display_name"] is None else user["display_name"])
        saved = st.form_submit_button("Сохранить имя", type="primary")
    if saved:
        profile.set_display_name(connection, user["username"], new_name)
        user["display_name"] = new_name.strip() or None
        st.session_state.user = user
        st.session_state.flash = "Имя сотрудника сохранено."
        st.rerun()

    st.divider()
    if st.button("Выйти из системы"):
        for key in ("user", "screen", "selected_shipment", "flash", "nav_radio", "doc_selected"):
            st.session_state.pop(key, None)
        st.rerun()


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------

RENDERERS = {
    "home": render_home,
    "registry": render_registry,
    "card": render_card,
    "documents": render_documents,
    "validation": render_validation,
    "dispatch": render_dispatch,
    "analytics": render_analytics,
    "profile": render_profile,
}


def main() -> None:
    st.set_page_config(page_title="SIBUR Rail Logistics", layout="wide")
    _inject_css()

    connection = connect()
    try:
        ensure_schema(connection)
        auth.provision(connection)
        profile.ensure_display_name_column(connection)

        user = st.session_state.get("user")
        if not user:
            render_login(connection)
            return

        # Refresh the cached user row so display_name edits are reflected.
        fresh = connection.execute(
            "SELECT * FROM users WHERE username = ?", (user["username"],)
        ).fetchone()
        if fresh is not None:
            user = dict(fresh)
            st.session_state.user = user

        _sidebar(user)
        flash = st.session_state.pop("flash", None)
        if flash:
            st.success(flash)

        screen = st.session_state.get("screen") or ROLE_NAV[user["role"]][0]
        if not _can_access(user["role"], screen):
            screen = ROLE_NAV[user["role"]][0]
        RENDERERS[screen](connection, user)
    finally:
        connection.close()


main()
