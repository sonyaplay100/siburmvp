"""Russian-language Streamlit application for the SIBUR pre-dispatch check.

Sections: Рабочий стол, Реестр отправок, Документы, Проверка документов,
Задачи, Подтверждение отправки, Аналитика и отчёты, Профиль.

The visual design is a premium enterprise SaaS style (dark navy sidebar, white
canvas, light grey sections, restrained blue accent). Authentication,
permissions, the validation engine and dispatch protection are reused
unchanged. Additive database changes include the task-history table and the
``display_name`` column handled by ``app.profile``.

Run with:

    streamlit run app/ui.py
"""

from __future__ import annotations

import html
import math
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

# When run via ``streamlit run app/ui.py`` the script directory (app/) is on
# sys.path, not the project root. Add the root so ``import app`` resolves.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app import auth, dispatch, profile, tasks, validation  # noqa: E402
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
  .block-container { padding: 1.15rem 2rem 2rem; max-width: 1500px; }
  h1, .stMarkdown h1 { font-size: 1.7rem !important; line-height: 1.25; margin: 0 0 .35rem; }
  h2, .stMarkdown h2 { font-size: 1.35rem !important; line-height: 1.3; }
  h3, .stMarkdown h3 { font-size: 1.08rem !important; line-height: 1.35; }
  [data-testid="stSubheader"] { margin-top: 1.2rem; }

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
  .page-sub { color: var(--muted); margin: 0 0 .85rem; font-size: 13px; }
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
  .brand { padding: 2px 2px 8px; }
  .brand-title { font-size: 21px; font-weight: 750; color: #FFFFFF; letter-spacing: 0.02em; }
  .brand-sub { font-size: 12.5px; color: #9FB0C4; margin-top: 2px; letter-spacing: 0.06em;
               text-transform: uppercase; }
  .user-name { font-size: 14.5px; font-weight: 600; color: #FFFFFF; }
  .user-role { font-size: 12.5px; color: #9FB0C4; margin-top: 1px; }

  section[data-testid="stSidebar"] div[role="radiogroup"] { gap: 3px; }
  section[data-testid="stSidebar"] label[data-baseweb="radio"] {
    padding: 7px 10px; border-radius: 7px; margin: 1px 0; cursor: pointer;
    color: #C7D2DF; font-size: 13.5px; transition: background 0.15s ease; }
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
  .sidebar-task-indicator { display:flex; align-items:center; gap:8px;
    margin:10px 0 2px; padding:6px 9px; border-radius:6px;
    background:rgba(255,255,255,0.055); color:#C7D2DF; font-size:12px; }
  .sidebar-task-dot { width:7px; height:7px; flex:0 0 auto; border-radius:50%;
    background:#76C69A; }
  .sidebar-task-count { color:#FFFFFF; font-weight:700; }

  /* ---------- Buttons ---------- */
  .stButton > button { min-height: 2.25rem; border-radius: 7px; border: 1px solid #D8DEE6;
    font-weight: 600; font-size: 13px; color: var(--navy); background: #FFFFFF;
    white-space: normal; line-height: 1.25; }
  .stButton > button:hover { border-color: var(--accent); color: var(--accent); }
  .stButton > button[kind="primary"] { background: var(--accent);
    border-color: var(--accent); color: #FFFFFF; }
  .stButton > button[kind="primary"]:hover { background: #1F66AC; border-color: #1F66AC; color: #FFFFFF; }

  /* ---------- KPI cards ---------- */
  .kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 4px 0 16px; }
  .kpi { background: #FFFFFF; border: 1px solid var(--border);
         border-radius: 9px; padding: 12px 15px; border-left: 3px solid var(--border); }
  .kpi.kpi-accent { border-left-color: var(--accent); }
  .kpi.kpi-ready { border-left-color: var(--green); }
  .kpi.kpi-blocked { border-left-color: var(--red); }
  .kpi .kpi-label { color: var(--label); font-size: 11px; font-weight: 650;
                    text-transform: uppercase; letter-spacing: 0.035em; }
  .kpi .kpi-value { color: var(--navy); font-size: 24px; font-weight: 700; margin-top: 3px; }

  /* ---------- Panels / cards ---------- */
  .panel { background: #FFFFFF; border: 1px solid var(--border);
           border-radius: 9px; padding: 14px 16px; margin-bottom: 12px; }
  .panel-title { font-size: 14px; font-weight: 700; color: var(--navy); margin-bottom: 10px; }
  .info-card { background: #FFFFFF; border: 1px solid var(--border);
               border-radius: 9px; padding: 14px 16px; margin-bottom: 12px; }
  .info-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px 18px; }
  .info-grid .k { color: var(--muted); font-size: 12.5px; }
  .info-grid .v { color: var(--text); font-size: 15px; font-weight: 600; margin-top: 2px; }

  /* ---------- Shipment details ---------- */
  .shipment-header { background:#FFFFFF; border:1px solid var(--border); border-radius:9px;
                     padding:16px 18px; margin:2px 0 12px; }
  .shipment-header-top { display:flex; align-items:flex-start; justify-content:space-between;
                         gap:16px; flex-wrap:wrap; }
  .shipment-header h1 { margin:0; color:var(--navy); font-size:22px; }
  .shipment-header-sub { color:var(--muted); margin-top:5px; font-size:13px; }
  .shipment-kpi-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr));
                       gap:9px; margin:0 0 14px; }
  .shipment-kpi { background:#FFFFFF; border:1px solid var(--border); border-radius:10px;
                  padding:11px 13px; min-width:0; }
  .shipment-kpi-label { color:var(--muted); font-size:11px; font-weight:700;
                        letter-spacing:.045em; text-transform:uppercase; }
  .shipment-kpi-value { color:var(--navy); font-size:17px; font-weight:700;
                        margin-top:5px; overflow-wrap:anywhere; }
  .shipment-kpi-ready .shipment-kpi-value { color:var(--green); }
  .shipment-kpi-blocked .shipment-kpi-value { color:var(--red); }
  .shipment-kpi-amber .shipment-kpi-value { color:var(--amber); }
  .shipment-info-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr));
                        gap:0 28px; background:#FFFFFF; border:1px solid var(--border);
                        border-radius:9px; padding:4px 16px; margin-bottom:14px; }
  .shipment-info-item { padding:9px 0; border-bottom:1px solid #EEF1F4; min-width:0; }
  .shipment-info-item:nth-last-child(-n+2) { border-bottom:0; }
  .shipment-info-label { color:var(--muted); font-size:12px; }
  .shipment-info-value { color:var(--text); font-size:14px; font-weight:600;
                         margin-top:3px; overflow-wrap:anywhere; }
  .shipment-finding { background:#FFFFFF; border:1px solid var(--border); border-left:3px solid var(--red);
                      border-radius:8px; padding:11px 13px; margin:7px 0; }
  .shipment-finding-head { display:flex; align-items:center; justify-content:space-between;
                           gap:12px; flex-wrap:wrap; }
  .shipment-finding-title { color:var(--navy); font-size:15px; font-weight:700; }
  .shipment-finding-code { color:var(--muted); font-size:12px; font-weight:700; margin-right:8px; }
  .shipment-finding-explanation { color:var(--text); font-size:13px; margin-top:8px; }
  .shipment-finding-values { display:flex; gap:18px; flex-wrap:wrap; margin-top:8px;
                             color:var(--muted); font-size:12px; }
  .shipment-finding-values strong { color:var(--text); }
  .shipment-severity { display:inline-block; padding:3px 9px; border-radius:999px;
                       background:#FBE7E7; color:#B93A3A; font-size:11px; font-weight:700; }
  .shipment-severity-warning { background:#FCF3DF; color:var(--amber); }
  @media (max-width:760px) {
    .block-container { padding: .8rem 1rem 1.5rem; }
    .kpi-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .shipment-kpi-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .shipment-info-grid { grid-template-columns:1fr; }
    .info-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .shipment-info-item:nth-last-child(2) { border-bottom:1px solid #EEF1F4; }
    .shipment-info-item:last-child { border-bottom:0; }
  }

  /* ---------- Documents registry header ---------- */
  .documents-total { text-align:right; padding-top:7px; color:var(--muted); font-size:13px; }
  .documents-total strong { color:var(--navy); font-size:19px; margin-right:4px; }

  /* ---------- Profile settings ---------- */
  div[class*="st-key-profile-header-card"],
  div[class*="st-key-profile-account-card"],
  div[class*="st-key-profile-security-card"],
  div[class*="st-key-profile-permissions-card"] {
    background:#FFFFFF; border:1px solid var(--border); border-radius:12px;
    padding:18px 22px; margin-bottom:18px; box-shadow:0 1px 2px rgba(16,24,40,0.04);
  }
  .profile-header-name { color:var(--navy); font-size:28px; font-weight:700; line-height:1.2; }
  .profile-header-role { color:var(--muted); font-size:15px; margin-top:7px; }
  .profile-avatar-default { width:136px; height:136px; display:block; }
  .profile-section-note { color:var(--muted); font-size:13px; margin:0 0 12px; }

  /* ---------- Badges ---------- */
  .badge { display: inline-block; padding: 3px 11px; border-radius: 999px;
           font-size: 12.5px; font-weight: 600; }
  .badge-ready { background: #E6F4EC; color: #1E7A4D; }
  .badge-blocked { background: #FBE7E7; color: #B93A3A; }
  .badge-progress { background: #EAF1FA; color: #2266A8; }
  .badge-none { background: #EEF1F4; color: #5B6672; }
  .badge-amber { background: #FCF3DF; color: var(--amber); }

  /* ---------- Readiness summary ---------- */
  .readiness-bar { display:flex; width:100%; height:9px; overflow:hidden;
                   background:#EEF1F4; border-radius:99px; margin:4px 0 12px; }
  .readiness-ready { background:#1E7A4D; height:100%; }
  .readiness-blocked { background:#B93A3A; height:100%; }
  .legend { display: flex; flex-direction: column; gap: 7px; }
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
  .dashboard-section-gap { height:10px; }
  div[class*="st-key-dashboard-quick-actions"] .stButton > button {
    min-height:1.9rem; padding:.35rem .55rem; font-size:12px;
  }
  div[class*="st-key-dashboard-task-"] .stButton > button {
    min-height:1.9rem; padding:.35rem .55rem; font-size:12px;
  }
  .dashboard-task-title { color:var(--navy); font-size:14px; font-weight:700;
    line-height:1.3; overflow-wrap:anywhere; }
  .dashboard-task-status { display:inline-block; margin-left:7px; padding:2px 8px;
    border-radius:999px; background:#EAF1FA; color:#2266A8;
    font-size:11px; font-weight:700; vertical-align:1px; }
  .dashboard-task-meta { margin-top:3px; color:var(--muted); font-size:11.5px;
    line-height:1.4; overflow-wrap:anywhere; }
  .dashboard-task-problem { margin-top:4px; color:var(--text); font-size:12px;
    line-height:1.4; display:-webkit-box; -webkit-line-clamp:2;
    -webkit-box-orient:vertical; overflow:hidden; }
  div[class*="st-key-dashboard-task-"] [data-testid="stVerticalBlockBorderWrapper"] > div {
    padding:.45rem .65rem !important;
  }
  .dashboard-activity { width:100%; overflow:hidden; border:1px solid var(--border);
    border-radius:8px; background:#FFFFFF; }
  .dashboard-activity table { width:100%; table-layout:fixed; border-collapse:collapse;
    font-size:11.5px; }
  .dashboard-activity th { background:#F5F7FA; color:var(--muted); font-weight:700;
    text-align:left; padding:7px 6px; border-bottom:1px solid var(--border); }
  .dashboard-activity td { color:var(--text); padding:7px 6px;
    border-bottom:1px solid #EEF1F4; vertical-align:top; overflow-wrap:anywhere; }
  .dashboard-activity tr:last-child td { border-bottom:0; }
  .dashboard-activity th:nth-child(1), .dashboard-activity td:nth-child(1) { width:25%; }
  .dashboard-activity th:nth-child(2), .dashboard-activity td:nth-child(2) { width:23%; }
  .dashboard-activity th:nth-child(3), .dashboard-activity td:nth-child(3) { width:17%; }
  .dashboard-activity th:nth-child(4), .dashboard-activity td:nth-child(4) { width:35%; }
  .dashboard-activity th:first-child, .dashboard-activity td:first-child {
    white-space:nowrap; font-variant-numeric:tabular-nums; }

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
  .empty-state { background: #FFFFFF; border: 1px dashed var(--border); border-radius: 9px;
                 padding: 18px; text-align: center; color: var(--muted); font-size: 13px; }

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
  [data-testid="stDataFrame"], [data-testid="stTable"] { background: #FFFFFF; border-radius: 8px; }
  [data-testid="stDataFrame"] * { color: var(--text); }
  [data-testid="stVerticalBlockBorderWrapper"] { border-radius: 8px !important; }
  [data-testid="stVerticalBlockBorderWrapper"] > div { padding: .8rem 1rem !important; }
  [data-testid="stDataFrame"] { margin: .25rem 0 .75rem; }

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
    if value in {"Готова", "Готово"}:
        return "background-color:#E6F4EC;color:#1E7A4D;font-weight:700;"
    if value in {"Заблокирована", "Заблокировано"}:
        return "background-color:#FBE7E7;color:#B93A3A;font-weight:700;"
    if value == "Предупреждение":
        return "background-color:#FCF3DF;color:#9A6B00;font-weight:700;"
    return ""


def _readiness_chart(ready: int, blocked: int) -> None:
    """Compact ready/blocked summary using the actual shipment totals."""
    total = ready + blocked
    if total == 0:
        st.markdown(
            '<div class="empty-state">Недостаточно данных для диаграммы.</div>',
            unsafe_allow_html=True,
        )
        return
    ready_pct = round(ready / total * 100)
    blocked_pct = 100 - ready_pct
    st.markdown(
        f"""
        <div class="panel">
          <div class="panel-title">Готовность отправок · {ready_pct}% готовы</div>
          <div class="readiness-bar" aria-label="Распределение статусов отправок">
            <span class="readiness-ready" style="width:{ready_pct}%;"></span>
            <span class="readiness-blocked" style="width:{blocked_pct}%;"></span>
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
    "validation": "Проверка документов", "tasks": "Задачи",
    "dispatch": "Подтверждение отправки",
    "analytics": "Аналитика и отчёты", "profile": "Профиль",
}

ROLE_NAV = {
    "sales_manager": ["home", "registry", "documents", "validation", "tasks", "profile"],
    "plant_laboratory": ["home", "registry", "documents", "validation", "tasks", "profile"],
    "logistics_coordinator": ["home", "registry", "documents", "validation", "tasks", "dispatch", "analytics", "profile"],
    "customs_broker": ["home", "registry", "documents", "validation", "tasks", "profile"],
    "head_of_rail_logistics": ["home", "registry", "documents", "validation", "tasks", "analytics", "profile"],
}


def _can_access(role: str, screen: str) -> bool:
    if screen == "card":
        return True
    return screen in ROLE_NAV[role]


def _open_card(shipment_id: str) -> None:
    st.session_state.selected_shipment = shipment_id
    st.session_state.screen = "card"
    st.rerun()


def _open_record_dialog(record_type: str, record_id: str | int) -> None:
    st.session_state.active_record_dialog = {
        "type": record_type,
        "id": record_id,
    }


def _close_record_dialog() -> None:
    st.session_state.pop("active_record_dialog", None)


def _open_task_shipment_dialog(task_rows: list[dict], row_index: int) -> bool:
    if not 0 <= row_index < len(task_rows):
        return False
    _open_record_dialog("shipment", task_rows[row_index]["shipment_id"])
    return True


def _handle_task_selection(
    task_rows: list[dict], selected_rows: list[int]
) -> bool:
    return bool(selected_rows) and _open_task_shipment_dialog(
        task_rows, selected_rows[0]
    )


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
                    st.session_state.pop("active_record_dialog", None)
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


def _sidebar(connection: sqlite3.Connection, user: dict) -> None:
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

        task_count = tasks.open_task_count(
            connection,
            None if user["role"] == "head_of_rail_logistics" else user["role"],
        )
        if task_count:
            count_label = (
                "Открытых задач в системе"
                if user["role"] == "head_of_rail_logistics"
                else "Открытых задач вашей роли"
            )
            st.markdown(
                '<div class="sidebar-task-indicator" role="status">'
                '<span class="sidebar-task-dot" aria-hidden="true"></span>'
                f'<span>{count_label}: <span class="sidebar-task-count">{task_count}</span></span>'
                "</div>",
                unsafe_allow_html=True,
            )

        st.divider()
        st.markdown(
            f'<div class="user-block"><div class="user-name">{profile.display_name(user)}</div>'
            f'<div class="user-role">{_label(ROLE_LABELS, user["role"])}</div></div>',
            unsafe_allow_html=True,
        )
        st.write("")
        if st.button("Выйти", width="stretch"):
            for key in (
                "user", "screen", "selected_shipment", "flash", "nav_radio",
                "active_record_dialog",
            ):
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


def _format_activity_timestamp(value: object) -> str:
    if value is None or not str(value).strip():
        return "—"
    text = str(value).strip()
    try:
        timestamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if timestamp.tzinfo is not None:
        timestamp = timestamp.astimezone()
    return timestamp.strftime("%d.%m.%Y, %H:%M")


def _activity_table(events: list[dict]) -> str:
    rows = []
    for event in events:
        rows.append(
            "<tr>"
            f'<td>{html.escape(_format_activity_timestamp(event["at"]))}</td>'
            f'<td>{html.escape(str(event["kind"]))}</td>'
            f'<td>{html.escape(str(event["shipment"]))}</td>'
            f'<td>{html.escape(str(event["description"]))}</td>'
            "</tr>"
        )
    return (
        '<div class="dashboard-activity"><table>'
        "<thead><tr><th>Время</th><th>Событие</th>"
        "<th>Отправка</th><th>Описание</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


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


def _render_task_cards(connection, role: str | None, empty_text: str) -> None:
    """Render a compact dashboard summary of unresolved tasks."""
    sql = """
        SELECT t.task_id, t.shipment_id, s.container_number, t.document_type,
               t.rule_id, t.field_name, t.description, t.responsible_role,
               t.status
        FROM tasks t
        JOIN shipments s ON s.shipment_id = t.shipment_id
        WHERE t.status = 'open'
    """
    params: tuple = ()
    if role is not None:
        sql += " AND t.responsible_role = ?"
        params = (role,)
    sql += " ORDER BY t.created_at DESC, t.task_id DESC LIMIT 7"
    rows = _rows(connection, sql, params)
    if not rows:
        st.markdown(f'<div class="empty-state">{empty_text}</div>', unsafe_allow_html=True)
        return

    task_rows = rows[:6]
    for task in task_rows:
        document_type = _label(
            DOC_TYPE_LABELS,
            task["document_type"],
            task["document_type"] or "Не указан",
        )
        responsible_role = _label(
            ROLE_LABELS, task["responsible_role"], "Не назначена"
        )
        problem = _label(RULE_LABELS, task["rule_id"], task["description"])
        if task["field_name"]:
            problem += " · " + _label(
                FIELD_LABELS, task["field_name"], task["field_name"]
            )
        with st.container(border=True, key=f"dashboard-task-{task['task_id']}"):
            details_col, action_col = st.columns(
                [4, 1.35], vertical_alignment="center"
            )
            with details_col:
                st.markdown(
                    '<div class="dashboard-task-title">'
                    f'{html.escape(str(task["shipment_id"]))}'
                    f'<span class="dashboard-task-status">'
                    f'{html.escape(TASK_STATUS_LABELS[task["status"]])}'
                    "</span></div>"
                    '<div class="dashboard-task-meta">'
                    f'Контейнер: {html.escape(str(task["container_number"] or "—"))}'
                    f' · {html.escape(document_type)}'
                    f' · {html.escape(responsible_role)}'
                    "</div>"
                    f'<div class="dashboard-task-problem">{html.escape(problem)}</div>',
                    unsafe_allow_html=True,
                )
            with action_col:
                if st.button(
                    "Открыть отправку",
                    key=f"dashboard-open-shipment-{task['task_id']}",
                    width="stretch",
                ):
                    _open_card(task["shipment_id"])

    if len(rows) > len(task_rows):
        st.caption(
            "Показаны последние 6 открытых задач. Остальные доступны в разделе «Задачи»."
        )


# --------------------------------------------------------------------------
# Рабочий стол
# --------------------------------------------------------------------------

def _quick_actions(connection, user) -> None:
    role = user["role"]
    allowed = ROLE_NAV[role]
    actions: list[tuple[str, str]] = []
    if "registry" in allowed:
        actions.append(("Открыть реестр отправок", "registry"))
    if "documents" in allowed:
        actions.append(("Перейти к документам", "documents"))
    if "validation" in allowed:
        actions.append(("Открыть проверку документов", "validation"))
    if "tasks" in allowed:
        actions.append(("Открыть задачи", "tasks"))
    if "dispatch" in allowed:
        actions.append(("Подтверждение отправки", "dispatch"))
    if "analytics" in allowed:
        actions.append(("Аналитика и отчёты", "analytics"))

    with st.container(border=True, key="dashboard-quick-actions"):
        for offset in range(0, len(actions), 2):
            columns = st.columns(2)
            for column, (label, screen) in zip(columns, actions[offset:offset + 2]):
                if column.button(
                    label, key=f"quick-{screen}", width="stretch"
                ):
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

    overview_col, actions_col = st.columns([1.4, 1])
    with overview_col:
        _readiness_chart(counts["ready"], counts["blocked"])
    with actions_col:
        st.subheader("Быстрые действия")
        _quick_actions(connection, user)

    st.markdown('<div class="dashboard-section-gap"></div>', unsafe_allow_html=True)
    work_col, activity_col = st.columns([1.35, 1])
    with work_col:
        if role == "head_of_rail_logistics":
            st.subheader("Оперативная сводка и задачи")
            st.caption("Оперативная сводка · только чтение")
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
                     "Готовы": r["ready"], "Заблокированы": r["blocked"]}
                    for r in routes
                ],
                width="stretch", hide_index=True,
            )
            _render_task_cards(connection, None, "Открытых задач нет.")
        elif role == "logistics_coordinator":
            st.subheader("Отправки, требующие внимания")
            _render_task_cards(connection, None, "Открытых задач нет.")
        else:
            st.subheader("Мои задачи")
            _render_task_cards(connection, role, "Открытых задач нет.")

    with activity_col:
        st.subheader("Последние изменения")
        events = _recent_events(connection, limit=6)
        if events:
            st.markdown(_activity_table(events), unsafe_allow_html=True)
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
               s.route_id, s.planned_dispatch, s.validation_status, s.dispatch_status,
               r.destination_country, r.destination_city,
               (SELECT COUNT(*) FROM documents d
                WHERE d.shipment_id = s.shipment_id AND d.is_current = 1) AS doc_count
        FROM shipments s
        LEFT JOIN routes r ON r.route_id = s.route_id
        ORDER BY s.shipment_id
        """,
    )


REGISTRY_PAGE_SIZE = 10
# Exactly seven columns with explicit pixel widths so every column stays visible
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
        "Статус проверки", ["ready", "warning", "blocked", None],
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
        "Плановая отправка": "planned_dispatch",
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
                "Плановая отправка": _shipment_date(row["planned_dispatch"]),
                "Количество документов": row["doc_count"],
                "Статус проверки": _label(
                    VALIDATION_LABELS, row["validation_status"], "Не проверено"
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
            "Номер отправки": st.column_config.TextColumn("Отправка", width=125),
            "Контейнер": st.column_config.TextColumn("Контейнер", width=125),
            "Покупатель": st.column_config.TextColumn("Покупатель", width=155),
            "Маршрут": st.column_config.TextColumn("Маршрут", width=95),
            "Плановая отправка": st.column_config.TextColumn(
                "Плановая отправка", width=125
            ),
            "Количество документов": st.column_config.NumberColumn(
                "Документов", width=95
            ),
            "Статус проверки": st.column_config.TextColumn(
                "Проверка", width=135
            ),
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


def _shipment_documents(connection: sqlite3.Connection, shipment_id: str) -> list[dict]:
    return _rows(
        connection,
        """
        SELECT d.*, dt.owner_role, dt.editable
        FROM documents d JOIN document_types dt ON dt.document_type = d.document_type
        WHERE d.shipment_id = ?
        ORDER BY d.document_type, d.is_current DESC, d.version DESC, d.document_id
        """,
        (shipment_id,),
    )


def _render_shipment_history(
    connection: sqlite3.Connection, shipment: dict
) -> None:
    events = _rows(
        connection,
        """
        SELECT e.edited_at AS at, d.document_type, d.document_number,
               e.field_name, e.value_before, e.value_after, e.role, e.reason
        FROM edits e
        JOIN documents d ON d.document_id = e.document_id
        WHERE d.shipment_id = ?
        ORDER BY e.edited_at DESC, e.id DESC
        """,
        (shipment["shipment_id"],),
    )
    history = [
        {
            "Дата": event["at"],
            "Действие": "Изменение документа",
            "Документ": (
                f'{_label(DOC_TYPE_LABELS, event["document_type"], event["document_type"])}'
                f' · № {event["document_number"]}'
            ),
            "Поле": _label(FIELD_LABELS, event["field_name"], event["field_name"]),
            "Было": event["value_before"] or "—",
            "Стало": event["value_after"] or "—",
            "Роль": _label(ROLE_LABELS, event["role"], event["role"] or "—"),
            "Причина": event["reason"] or "—",
        }
        for event in events
    ]
    if shipment["confirmed_at"]:
        history.insert(
            0,
            {
                "Дата": shipment["confirmed_at"],
                "Действие": "Подтверждение отправки",
                "Документ": "—",
                "Поле": "—",
                "Было": "В работе",
                "Стало": "Отправлено",
                "Роль": _label(
                    ROLE_LABELS, shipment["confirmed_by"], shipment["confirmed_by"] or "—"
                ),
                "Причина": "—",
            },
        )

    st.subheader("История изменений и действий")
    if history:
        st.dataframe(history, width="stretch", hide_index=True)
    else:
        st.caption("Изменений и действий пока нет.")


def _shipment_date(value: object) -> str:
    if value is None or str(value).strip() == "":
        return "—"
    text = str(value)
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return text


def _shipment_info(items: list[tuple[str, object]]) -> None:
    cells = "".join(
        '<div class="shipment-info-item">'
        f'<div class="shipment-info-label">{html.escape(label)}</div>'
        f'<div class="shipment-info-value">{html.escape("—" if value is None or str(value) == "" else str(value))}</div>'
        "</div>"
        for label, value in items
    )
    st.markdown(f'<div class="shipment-info-grid">{cells}</div>', unsafe_allow_html=True)


def _shipment_kpis(cards: list[tuple[str, object, str]]) -> None:
    cells = "".join(
        f'<div class="shipment-kpi shipment-kpi-{html.escape(tone)}">'
        f'<div class="shipment-kpi-label">{html.escape(label)}</div>'
        f'<div class="shipment-kpi-value">{html.escape("—" if value is None or str(value) == "" else str(value))}</div>'
        "</div>"
        for label, value, tone in cards
    )
    st.markdown(f'<div class="shipment-kpi-grid">{cells}</div>', unsafe_allow_html=True)


def _shipment_document_status(value: object) -> str:
    labels = {"Approved (demo)": "Согласован (демо)", "Draft": "Черновик"}
    return labels.get(str(value), str(value) if value is not None else "—")


def _shipment_finding_value(field_name: str | None, value: object) -> str:
    if field_name == "status":
        return _shipment_document_status(value)
    return _format_finding_value(field_name, value)


def _shipment_document_check(
    document: dict, findings: list[dict], shipment_status: str | None
) -> tuple[str, str]:
    if not document["is_current"]:
        return "Архивная версия — не проверялась", "none"
    if shipment_status is None:
        return "Не проверена", "none"

    blocking_rules = sorted({
        finding["rule_id"]
        for finding in findings
        if finding["severity"] == "Block"
    })
    if blocking_rules:
        return (
            "Блокирующее несоответствие · " + ", ".join(blocking_rules),
            "blocked",
        )
    if findings:
        rules = sorted({finding["rule_id"] for finding in findings})
        return "Есть замечания · " + ", ".join(rules), "amber"
    return "Нарушений не выявлено", "ready"


def _parse_value(raw: str, kind: str):
    raw = raw.strip()
    if raw == "":
        return None
    if kind == "int":
        return int(float(raw))
    return raw


def _render_edit_form(
    connection: sqlite3.Connection,
    user: dict,
    document: dict,
    *,
    form_scope: str,
) -> None:
    form_key = f"edit-{form_scope}-{document['document_id']}"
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


def render_card(
    connection: sqlite3.Connection,
    user: dict,
    shipment_id: str | None = None,
    *,
    in_dialog: bool = False,
) -> None:
    shipment_id = shipment_id or st.session_state.get("selected_shipment")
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

    if in_dialog:
        title_col = st.container()
    else:
        title_col, back_col = st.columns([4, 1])
    status_text = _label(VALIDATION_LABELS, shipment["validation_status"])
    status_badge = _badge(status_text, _validation_tone(shipment["validation_status"]))
    title_col.markdown(
        '<div class="shipment-header"><div class="shipment-header-top">'
        f'<div><h1>{html.escape(str(shipment_id))}</h1>'
        f'<div class="shipment-header-sub">Покупатель: '
        f'{html.escape(str(shipment["buyer"] or "—"))} · Контейнер: '
        f'{html.escape(str(shipment["container_number"] or "—"))}</div></div>'
        f'<div>{status_badge}</div></div></div>',
        unsafe_allow_html=True,
    )
    if not in_dialog:
        with back_col:
            st.write("")
            if st.button("← К реестру", width="stretch"):
                st.session_state.screen = "registry"
                st.rerun()

    _shipment_kpis(
        [
            ("Статус проверки", status_text, _validation_tone(shipment["validation_status"])),
            ("Статус отправки", _label(DISPATCH_LABELS, shipment["dispatch_status"]), ""),
            ("Масса нетто", f'{shipment["net_weight_kg"]} кг' if shipment["net_weight_kg"] is not None else "—", "accent"),
            ("Плановая отправка", _shipment_date(shipment["planned_dispatch"]), ""),
        ]
    )

    st.subheader("Информация об отправке")
    _shipment_info(
        [
            ("Покупатель", shipment["buyer"]), ("Марка продукта", shipment["grade"]),
            ("Партия", shipment["batch_number"]), ("Маршрут", shipment["route_id"]),
            ("Станция отправления", shipment["departure_station"]),
            ("Направление", " ".join(part for part in (shipment["destination_country"], shipment["destination_city"]) if part)),
            ("Контейнер", shipment["container_number"]), ("Пломба", shipment["seal_number"]),
            ("Плановая отправка", _shipment_date(shipment["planned_dispatch"])),
            ("Количество мест", shipment["bags"]),
            ("Масса брутто, кг", shipment["cargo_gross_weight_kg"]),
            ("Масса нетто, кг", shipment["net_weight_kg"]),
        ]
    )

    documents = _shipment_documents(connection, shipment_id)
    findings = _rows(
        connection,
        """
        SELECT f.*, d.document_type
        FROM findings f
        LEFT JOIN documents d ON d.document_id = f.document_id
        WHERE f.shipment_id = ?
        ORDER BY f.rule_id, f.id
        """,
        (shipment_id,),
    )
    findings_by_document: dict[str, list[dict]] = {}
    for finding in findings:
        if finding["document_id"] is not None:
            findings_by_document.setdefault(finding["document_id"], []).append(finding)

    st.subheader("Документы")
    if documents:
        for document in documents:
            with st.container(border=True):
                doc_col, version_col, status_col, check_col, action_col = st.columns(
                    [2.2, 0.9, 1.35, 2.1, 1]
                )
                doc_col.markdown(
                    f"**{_label(DOC_TYPE_LABELS, document['document_type'], 'Документ')}**  \n"
                    f"№ {document['document_number']}"
                )
                version_col.caption(
                    "Текущая версия" if document["is_current"] else "Архивная версия"
                )
                status_col.caption("Статус документа")
                status_col.markdown(
                    _badge(
                        html.escape(_shipment_document_status(document["status"])),
                        "none",
                    ),
                    unsafe_allow_html=True,
                )
                check_label, check_tone = _shipment_document_check(
                    document,
                    findings_by_document.get(document["document_id"], []),
                    shipment["validation_status"],
                )
                check_col.caption("Автоматическая проверка")
                check_col.markdown(
                    _badge(html.escape(check_label), check_tone),
                    unsafe_allow_html=True,
                )
                if action_col.button(
                    "Просмотреть",
                    key=f"shipment-doc-view-{document['document_id']}",
                    width="stretch",
                ):
                    _open_record_dialog("document", document["document_id"])
    else:
        st.info("Документы по этой отправке не найдены.")

    st.subheader("Результаты проверки")
    if not findings:
        if shipment["validation_status"] == "ready":
            st.success("Несоответствий не найдено. Отправка готова.")
        elif shipment["validation_status"] == "blocked":
            st.info("Блокирующий статус установлен; сохранённых результатов проверки нет.")
        else:
            st.info("Для этой отправки пока нет результатов проверки.")
    else:
        for finding in findings:
            rule_id = str(finding["rule_id"])
            title = _label(RULE_LABELS, rule_id, f"Проверка {rule_id}")
            doc_type = _label(
                DOC_TYPE_LABELS, finding["document_type"], "документ"
            )
            if rule_id == "D01":
                explanation = (
                    "Не найден обязательный документ: "
                        f"{_shipment_finding_value(finding['field_name'], finding['expected_value'])}."
                )
            else:
                field_label = _label(
                    FIELD_LABELS, finding["field_name"], "данные документа"
                )
                explanation = (
                    f"Значение поля «{field_label}» в документе «{doc_type}» "
                    "не прошло эту проверку."
                )
            severity_class = (
                "shipment-severity"
                if finding["severity"] == "Block"
                else "shipment-severity shipment-severity-warning"
            )
            severity = _label(
                SEVERITY_LABELS, finding["severity"], "Требует внимания"
            )
            expected = _shipment_finding_value(
                finding["field_name"], finding["expected_value"]
            )
            actual = _shipment_finding_value(
                finding["field_name"], finding["actual_value"]
            )
            with st.container(border=True):
                finding_col, action_col = st.columns([5, 1])
                finding_col.markdown(
                    '<div class="shipment-finding-head">'
                    f'<div class="shipment-finding-title"><span class="shipment-finding-code">'
                    f'{html.escape(rule_id)}</span>{html.escape(title)}</div>'
                    f'<span class="{severity_class}">{html.escape(severity)}</span></div>'
                    f'<div class="shipment-finding-explanation">{html.escape(explanation)}</div>'
                    '<div class="shipment-finding-values">'
                    f'<span>Ожидалось: <strong>{html.escape(expected)}</strong></span>'
                    f'<span>Фактически: <strong>{html.escape(actual)}</strong></span>'
                    "</div>",
                    unsafe_allow_html=True,
                )
                if action_col.button(
                    "Исправить",
                    key=f"finding-correction-{finding['id']}",
                    width="stretch",
                ):
                    _open_record_dialog("finding", finding["id"])

    owned = [
        doc for doc in documents
        if doc["is_current"]
        and doc["owner_role"] == user["role"]
        and doc["editable"] == 1
    ]
    st.subheader("Редактирование документов")
    if owned:
        st.markdown(
            '<div class="muted">Доступны только актуальные документы, разрешённые вашей ролью. '
            'Изменения сохраняются в истории, затем проверка выполняется повторно.</div>',
            unsafe_allow_html=True,
        )
        for document in owned:
            title = _label(DOC_TYPE_LABELS, document["document_type"], document["document_type"])
            with st.expander(f"{title} — {document['document_number']}"):
                _render_edit_form(
                    connection,
                    user,
                    document,
                    form_scope=f"shipment-card-{shipment_id}",
                )
    else:
        st.caption("Нет актуальных документов, доступных для редактирования вашей ролью.")

    _render_shipment_history(connection, shipment)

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
    rows = _rows(
        connection,
        """
        SELECT d.*, dt.owner_role, dt.editable, s.container_number,
               s.validation_status
        FROM documents d
        JOIN document_types dt ON dt.document_type = d.document_type
        JOIN shipments s ON s.shipment_id = d.shipment_id
        ORDER BY d.shipment_id, d.document_type
        """,
    )
    findings_by_document: dict[str, list[dict]] = {}
    for finding in _rows(
        connection,
        """
        SELECT document_id, rule_id, field_name, expected_value,
               actual_value, severity
        FROM findings
        WHERE document_id IS NOT NULL
        ORDER BY rule_id, id
        """,
    ):
        findings_by_document.setdefault(finding["document_id"], []).append(finding)
    for row in rows:
        row["document_findings"] = findings_by_document.get(row["document_id"], [])
    return rows


def _document_owner_label(document: dict) -> str:
    if document["document_type"] == "Certificate of origin":
        return "Только просмотр"
    return _label(ROLE_LABELS, document["owner_role"], "—")


def _document_registry_status_style(value: str) -> str:
    if value.startswith("Блокирующее несоответствие"):
        return "color:#B93A3A;background-color:#FBE7E7;font-weight:700;"
    if value.startswith("Есть замечания"):
        return "color:#9A6B00;background-color:#FCF3DF;font-weight:700;"
    if value == "Нарушений не выявлено":
        return "color:#1E7A4D;background-color:#E6F4EC;font-weight:700;"
    if "· Текущая" in value or "· Архивная" in value:
        return "color:#2266A8;font-weight:600;"
    return "color:#5B6672;"


def _document_registry_version_label(document: dict) -> str:
    version_state = "Текущая" if document["is_current"] else "Архивная"
    return f"{document['version']} · {version_state}"


def _document_validation_filter_label(document: dict) -> str:
    check_label, tone = _shipment_document_check(
        document, document["document_findings"], document["validation_status"]
    )
    if tone == "blocked":
        return "Есть блокирующие ошибки"
    if tone == "amber":
        return "Есть замечания"
    if tone == "ready":
        return "Нарушений не выявлено"
    return check_label


def _reset_documents_page() -> None:
    st.session_state.documents_page = 1


def _set_documents_page(page: int) -> None:
    st.session_state.documents_page = page


def _document_for_cell_selection(
    page_rows: list[dict], selected_cells: list[tuple[int, int]]
) -> dict | None:
    if not selected_cells:
        return None
    row_index = selected_cells[0][0]
    return page_rows[row_index] if 0 <= row_index < len(page_rows) else None


def _sort_documents(
    documents: list[dict], sort_by: str, descending: bool
) -> list[dict]:
    sort_keys = {
        "Отправка": lambda row: str(row["shipment_id"]).casefold(),
        "Тип документа": lambda row: _label(
            DOC_TYPE_LABELS, row["document_type"], row["document_type"]
        ).casefold(),
        "Номер документа": lambda row: str(row["document_number"]).casefold(),
        "Контейнер": lambda row: str(row["container_number"] or "").casefold(),
        "Версия": lambda row: int(row["version"]),
        "Ответственная роль": lambda row: _document_owner_label(row).casefold(),
        "Статус проверки": lambda row: _document_validation_filter_label(row).casefold(),
    }
    return sorted(documents, key=sort_keys[sort_by], reverse=descending)


def _render_document_detail(
    connection: sqlite3.Connection,
    user: dict,
    document: dict,
    *,
    form_scope: str,
) -> None:
    check_label, check_tone = _shipment_document_check(
        document, document["document_findings"], document["validation_status"]
    )
    version_label = (
        f"{'Текущая' if document['is_current'] else 'Архивная'} · "
        f"версия {document['version']}"
    )
    _info_card(
        [
            ("Номер документа", document["document_number"]),
            ("Отправка", document["shipment_id"]),
            ("Контейнер", document["container_number"] or "—"),
            ("Версия", version_label),
            ("Ответственная роль", _document_owner_label(document)),
            ("Статус документа", _shipment_document_status(document["status"])),
            ("Результат проверки", check_label),
            ("Дата документа", _shipment_date(document["issue_date"])),
        ]
        + [
            (label, document[field] if document[field] is not None else "—")
            for field, label in DOC_FIELD_ORDER
            if field not in {"document_number", "version", "status", "issue_date"}
        ]
    )

    if document["document_findings"]:
        st.markdown("#### Результаты автоматической проверки")
        for finding in document["document_findings"]:
            rule_id = str(finding["rule_id"])
            title = _label(RULE_LABELS, rule_id, f"Проверка {rule_id}")
            severity = _label(
                SEVERITY_LABELS, finding["severity"], "Требует внимания"
            )
            severity_class = (
                "shipment-severity"
                if finding["severity"] == "Block"
                else "shipment-severity shipment-severity-warning"
            )
            field_label = _label(
                FIELD_LABELS, finding["field_name"], "данные документа"
            )
            explanation = (
                f"Значение поля «{field_label}» документа не прошло проверку."
            )
            expected = _shipment_finding_value(
                finding["field_name"], finding["expected_value"]
            )
            actual = _shipment_finding_value(
                finding["field_name"], finding["actual_value"]
            )
            st.markdown(
                '<div class="shipment-finding"><div class="shipment-finding-head">'
                f'<div class="shipment-finding-title"><span class="shipment-finding-code">'
                f'{html.escape(rule_id)}</span>{html.escape(title)}</div>'
                f'<span class="{severity_class}">{html.escape(severity)}</span></div>'
                f'<div class="shipment-finding-explanation">{html.escape(explanation)}</div>'
                '<div class="shipment-finding-values">'
                f'<span>Ожидалось: <strong>{html.escape(expected)}</strong></span>'
                f'<span>Фактически: <strong>{html.escape(actual)}</strong></span>'
                "</div></div>",
                unsafe_allow_html=True,
            )
    elif check_tone == "ready":
        st.success("По результатам проверки нарушений не выявлено.")
    else:
        st.info(check_label)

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
            _render_edit_form(
                connection, user, document, form_scope=form_scope
            )
    else:
        st.caption("Документ доступен только для чтения для вашей роли.")


@st.dialog(
    "Сведения",
    width="large",
    dismissible=True,
    on_dismiss=_close_record_dialog,
)
def _render_active_record_dialog(username: str) -> None:
    dialog = st.session_state.get("active_record_dialog")
    if not dialog:
        return

    connection = connect()
    try:
        user_row = connection.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user_row is None:
            st.error("Не удалось определить пользователя.")
            return
        user = dict(user_row)
        document_rows = _document_rows(connection)
        record_type = dialog.get("type")
        record_id = dialog.get("id")

        if record_type == "document":
            document = next(
                (row for row in document_rows if row["document_id"] == record_id),
                None,
            )
            if document is None:
                st.warning("Документ больше не найден.")
            else:
                st.subheader(
                    f"{_label(DOC_TYPE_LABELS, document['document_type'], 'Документ')} "
                    f"— № {document['document_number']}"
                )
                _render_document_detail(
                    connection,
                    user,
                    document,
                    form_scope=f"record-dialog-{record_type}-{record_id}",
                )
        elif record_type == "finding":
            finding = connection.execute(
                """
                SELECT f.*, d.document_type
                FROM findings f
                LEFT JOIN documents d ON d.document_id = f.document_id
                WHERE f.id = ?
                """,
                (record_id,),
            ).fetchone()
            if finding is None:
                st.warning("Несоответствие больше не найдено. Обновите результаты проверки.")
            else:
                finding = dict(finding)
                st.subheader(
                    _label(
                        RULE_LABELS,
                        finding["rule_id"],
                        finding["description"],
                    )
                )
                st.markdown(
                    f"**Отправка:** {html.escape(finding['shipment_id'])}  \n"
                    f"**Документ:** {html.escape(_label(DOC_TYPE_LABELS, finding['document_type'], 'Не указан'))}  \n"
                    f"**Ожидалось:** {html.escape(_format_finding_value(finding['field_name'], finding['expected_value']))}  \n"
                    f"**Фактически:** {html.escape(_format_finding_value(finding['field_name'], finding['actual_value']))}"
                )
                document = next(
                    (
                        row
                        for row in document_rows
                        if row["document_id"] == finding["document_id"]
                    ),
                    None,
                )
                if document is not None:
                    _render_document_detail(
                        connection,
                        user,
                        document,
                        form_scope=f"record-dialog-{record_type}-{record_id}",
                    )
                else:
                    st.info(
                        "Документ отсутствует. Создание новых документов "
                        "в приложении не предусмотрено."
                    )
        elif record_type == "shipment":
            render_card(
                connection,
                user,
                shipment_id=str(record_id),
                in_dialog=True,
            )
        else:
            st.error("Не удалось определить тип открываемой записи.")
    finally:
        connection.close()

    if st.button(
        "Закрыть",
        key=f"record-dialog-close-{dialog.get('type')}-{dialog.get('id')}",
    ):
        _close_record_dialog()
        st.rerun()


def _document_matches(
    document: dict,
    *,
    query: str,
    document_type: str,
    validation_status: str,
    version: str,
    responsible_role: str,
) -> bool:
    if document_type != "Все типы" and _label(
        DOC_TYPE_LABELS, document["document_type"], document["document_type"]
    ) != document_type:
        return False
    if validation_status != "Все статусы" and _document_validation_filter_label(
        document
    ) != validation_status:
        return False
    if version == "Текущая" and not document["is_current"]:
        return False
    if version == "Архивная" and document["is_current"]:
        return False
    if responsible_role != "Все роли" and _document_owner_label(
        document
    ) != responsible_role:
        return False
    if query:
        searchable = " ".join(
            str(document[field] or "")
            for field in ("document_number", "shipment_id", "container_number")
        ).casefold()
        if query not in searchable:
            return False
    return True


def render_documents(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Документы")
    rows = _document_rows(connection)
    header_col, count_col = st.columns([4, 1])
    header_col.markdown(
        '<div class="page-sub">Центральный реестр документов по всем отправкам</div>',
        unsafe_allow_html=True,
    )
    count_col.markdown(
        f'<div class="documents-total">Всего документов: '
        f'<strong>{len(rows)}</strong></div>',
        unsafe_allow_html=True,
    )

    if "documents_page" not in st.session_state:
        st.session_state.documents_page = 1

    search_col, type_col, status_col, version_col, role_col = st.columns(
        [2.2, 1.4, 1.5, 1, 1.6]
    )
    query = search_col.text_input(
        "Поиск по реестру",
        placeholder="Номер документа, отправки или контейнера",
        key="documents-search",
        on_change=_reset_documents_page,
    ).strip().casefold()
    type_options = ["Все"] + sorted(
        {
            _label(DOC_TYPE_LABELS, row["document_type"], row["document_type"])
            for row in rows
        }
    )
    type_filter = type_col.selectbox(
        "Тип документа",
        ["Все типы"] + type_options[1:],
        key="documents-type-filter-v2",
        on_change=_reset_documents_page,
    )
    status_options = sorted(
        {_document_validation_filter_label(row) for row in rows}
    )
    status_filter = status_col.selectbox(
        "Статус проверки",
        ["Все статусы"] + status_options,
        key="documents-validation-filter",
        on_change=_reset_documents_page,
    )
    version_filter = version_col.selectbox(
        "Версия",
        ["Все версии", "Текущая", "Архивная"],
        key="documents-version-filter",
        on_change=_reset_documents_page,
    )
    role_options = ["Все роли"] + sorted({_document_owner_label(row) for row in rows})
    role_filter = role_col.selectbox(
        "Ответственная роль",
        role_options,
        key="documents-role-filter-v2",
        on_change=_reset_documents_page,
    )
    sort_col, order_col, _spacer = st.columns([1.5, 1.5, 4])
    sort_by = sort_col.selectbox(
        "Сортировать по",
        [
            "Отправка", "Тип документа", "Номер документа", "Контейнер",
            "Версия", "Ответственная роль", "Статус проверки",
        ],
        key="documents-sort-by",
        on_change=_reset_documents_page,
    )
    sort_order = order_col.selectbox(
        "Порядок",
        ["По возрастанию", "По убыванию"],
        key="documents-sort-order",
        on_change=_reset_documents_page,
    )

    filtered = [
        row for row in rows
        if _document_matches(
            row,
            query=query,
            document_type=type_filter,
            validation_status=status_filter,
            version=version_filter,
            responsible_role=role_filter,
        )
    ]
    filtered = _sort_documents(
        filtered, sort_by, descending=sort_order == "По убыванию"
    )
    if not filtered:
        st.info("По заданным условиям документы не найдены.")
        return

    page_size = 15
    total_pages = max(1, (len(filtered) + page_size - 1) // page_size)
    page = min(max(1, st.session_state.documents_page), total_pages)
    st.session_state.documents_page = page
    start = (page - 1) * page_size
    page_rows = filtered[start:start + page_size]

    display = []
    for row in page_rows:
        check_label, _ = _shipment_document_check(
            row, row["document_findings"], row["validation_status"]
        )
        display.append(
            {
                "Тип документа": _label(
                    DOC_TYPE_LABELS, row["document_type"], row["document_type"]
                ),
                "Номер документа": row["document_number"],
                "Отправка": row["shipment_id"],
                "Контейнер": row["container_number"] or "—",
                "Версия": _document_registry_version_label(row),
                "Ответственная роль": _document_owner_label(row),
                "Статус проверки": check_label,
            }
        )
    frame = pd.DataFrame(display)
    styled_frame = frame.style.map(
        _document_registry_status_style,
        subset=["Версия", "Статус проверки"],
    )
    st.caption(f"Документы {start + 1}–{start + len(page_rows)} из {len(filtered)}")
    table_nonce = st.session_state.get("documents_table_nonce", 0)
    event = st.dataframe(
        styled_frame,
        width="stretch",
        hide_index=True,
        height=480,
        row_height=38,
        on_select="rerun",
        selection_mode="single-cell",
        key=f"documents-registry-table-{table_nonce}-{page}",
        column_config={
            "Тип документа": st.column_config.TextColumn(
                "Тип документа", width=225
            ),
            "Номер документа": st.column_config.TextColumn(
                "Номер документа", width=195
            ),
            "Отправка": st.column_config.TextColumn("Отправка", width=90),
            "Контейнер": st.column_config.TextColumn("Контейнер", width=110),
            "Версия": st.column_config.TextColumn("Версия", width=105),
            "Ответственная роль": st.column_config.TextColumn(
                "Ответственная роль", width=190
            ),
            "Статус проверки": st.column_config.TextColumn(
                "Статус проверки", width=235
            ),
        },
    )
    selected_cells = event.selection.cells if event and event.selection else []
    selected_document = _document_for_cell_selection(page_rows, selected_cells)
    if selected_document is not None:
        _open_record_dialog("document", selected_document["document_id"])
        st.session_state.documents_table_nonce = table_nonce + 1

    page_col, label_col, next_col = st.columns([1, 2, 1])
    page_col.button(
        "← Назад",
        disabled=page <= 1,
        on_click=_set_documents_page,
        args=(page - 1,),
        key="documents-previous-page",
        width="stretch",
    )
    label_col.markdown(
        f'<div style="text-align:center;padding-top:8px;color:#667085;">'
        f'Страница {page} из {total_pages}</div>',
        unsafe_allow_html=True,
    )
    next_col.button(
        "Вперёд →",
        disabled=page >= total_pages,
        on_click=_set_documents_page,
        args=(page + 1,),
        key="documents-next-page",
        width="stretch",
    )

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

    results_tab, rules_tab = st.tabs(
        ["Результаты проверки", "Правила проверки"]
    )
    findings = _rows(
        connection,
        """
        SELECT f.id, f.shipment_id, s.container_number, f.document_id,
               d.document_type, f.rule_id, f.field_name, f.expected_value,
               f.actual_value, f.description, f.severity, f.responsible_role,
               f.detected_at, s.validation_status
        FROM findings f
        JOIN shipments s ON s.shipment_id = f.shipment_id
        LEFT JOIN documents d ON d.document_id = f.document_id
        ORDER BY CASE WHEN f.severity = 'Block' THEN 0 ELSE 1 END,
                 f.shipment_id, f.rule_id
        """,
    )
    with results_tab:
        col1, col2, col3, col4 = st.columns([1.2, 1, 1.4, 1.2])
        f_shipment = col1.selectbox(
            "Отправка", ["Все"] + sorted({f["shipment_id"] for f in findings}),
            key="validation-shipment-filter",
        )
        f_rule = col2.selectbox(
            "Правило", ["Все"] + sorted({f["rule_id"] for f in findings}),
            key="validation-rule-filter",
        )
        f_type = col3.selectbox(
            "Тип документа",
            ["Все"] + sorted({
                _label(DOC_TYPE_LABELS, f["document_type"], "Не указан")
                for f in findings
            }),
            key="validation-document-filter",
        )
        f_status = col4.selectbox(
            "Статус отправки",
            ["Все", "ready", "blocked"],
            format_func=lambda value: (
                "Все" if value == "Все" else _label(VALIDATION_LABELS, value)
            ),
            key="validation-status-filter",
        )

        shown = [
            row for row in findings
            if (f_shipment == "Все" or row["shipment_id"] == f_shipment)
            and (f_rule == "Все" or row["rule_id"] == f_rule)
            and (
                f_type == "Все"
                or _label(DOC_TYPE_LABELS, row["document_type"], "Не указан") == f_type
            )
            and (f_status == "Все" or row["validation_status"] == f_status)
        ]
        if shown:
            frame = pd.DataFrame(
                [
                    {
                        "Отправка": row["shipment_id"],
                        "Контейнер": row["container_number"],
                        "Документ": _label(
                            DOC_TYPE_LABELS, row["document_type"], "Не указан"
                        ),
                        "Правило": _label(RULE_LABELS, row["rule_id"], row["rule_id"]),
                        "Проблема": _label(
                            RULE_LABELS, row["rule_id"], row["description"]
                        ),
                        "Ожидалось": _format_finding_value(
                            row["field_name"], row["expected_value"]
                        ),
                        "Фактически": _format_finding_value(
                            row["field_name"], row["actual_value"]
                        ),
                        "Важность": _label(
                            SEVERITY_LABELS, row["severity"], row["severity"]
                        ),
                    }
                    for row in shown
                ]
            )
            styled = frame.style.map(
                lambda value: (
                    "background-color:#FBE7E7;color:#B93A3A;font-weight:700;"
                    if value == "Блокирующая" else ""
                ),
                subset=["Важность"],
            )
            st.caption("Выберите строку, чтобы открыть подробности и доступное исправление.")
            nonce = st.session_state.get("validation_findings_nonce", 0)
            event = st.dataframe(
                styled,
                width="stretch",
                hide_index=True,
                on_select="rerun",
                selection_mode="single-cell",
                key=f"validation-findings-{nonce}",
                column_config={
                    "Отправка": st.column_config.TextColumn("Отправка", width=115),
                    "Контейнер": st.column_config.TextColumn("Контейнер", width=125),
                    "Документ": st.column_config.TextColumn("Документ", width=205),
                    "Правило": st.column_config.TextColumn("Правило", width=210),
                    "Проблема": st.column_config.TextColumn("Проблема", width=280),
                    "Ожидалось": st.column_config.TextColumn("Ожидалось", width=140),
                    "Фактически": st.column_config.TextColumn("Фактически", width=140),
                    "Важность": st.column_config.TextColumn("Важность", width=120),
                },
            )
            cells = event.selection.cells if event and event.selection else []
            if cells and 0 <= cells[0][0] < len(shown):
                _open_record_dialog("finding", shown[cells[0][0]]["id"])
                st.session_state.validation_findings_nonce = nonce + 1
        else:
            st.info("Несоответствий по заданным фильтрам нет.")

    with rules_tab:
        st.caption("Проверки, применяемые при повторной валидации.")
        st.dataframe(
            [
                {
                    "Код": rule["rule_id"],
                    "Описание": _label(RULE_LABELS, rule["rule_id"], rule["check_name"]),
                    "Проверяемое поле": _label(
                        FIELD_LABELS, RULE_FIELDS.get(rule["rule_id"]), "—"
                    ),
                    "Важность": _label(SEVERITY_LABELS, rule["severity"], rule["severity"]),
                }
                for rule in rules
            ],
            width="stretch",
            hide_index=True,
        )


# --------------------------------------------------------------------------
# Задачи
# --------------------------------------------------------------------------

TASK_STATUS_LABELS = {"open": "Открыта", "resolved": "Решена"}


def _task_problem_description(task: dict) -> str:
    title = _label(RULE_LABELS, task["rule_id"], task["description"])
    if task["field_name"] is None:
        return title
    field = _label(FIELD_LABELS, task["field_name"], task["field_name"])
    expected = _format_finding_value(task["field_name"], task["expected_value"])
    actual = _format_finding_value(task["field_name"], task["actual_value"])
    return f"{title}\n{field}: ожидалось {expected}, получено {actual}"


def render_tasks(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Задачи")
    is_head = user["role"] == "head_of_rail_logistics"
    st.markdown(
        '<div class="page-sub">'
        + (
            "Общий реестр задач. Доступ только для чтения."
            if is_head
            else "Задачи, назначенные вашей роли."
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    sql = """
        SELECT t.task_id, t.shipment_id, s.container_number, t.document_type,
               t.rule_id, t.field_name, t.expected_value, t.actual_value,
               t.description, t.responsible_role, t.status, t.created_at
        FROM tasks t
        JOIN shipments s ON s.shipment_id = t.shipment_id
    """
    params: tuple = ()
    if not is_head:
        sql += " WHERE t.responsible_role = ?"
        params = (user["role"],)
    sql += " ORDER BY t.created_at DESC, t.task_id DESC"
    rows = _rows(connection, sql, params)

    role_col, type_col = st.columns([1, 1])

    if is_head:
        role_options = ["Все роли", "Не назначена", *ROLE_LABELS]
        role_filter = role_col.selectbox(
            "Ответственная роль",
            role_options,
            format_func=lambda value: (
                value
                if value in {"Все роли", "Не назначена"}
                else ROLE_LABELS[value]
            ),
            key="tasks-role-filter",
        )
    else:
        role_filter = role_col.selectbox(
            "Ответственная роль",
            [user["role"]],
            format_func=lambda value: ROLE_LABELS[value],
            key="tasks-role-filter",
        )

    document_types = sorted(
        {row["document_type"] for row in rows if row["document_type"] is not None}
    )
    document_options = ["Все документы", *document_types]
    document_filter = type_col.selectbox(
        "Тип документа",
        document_options,
        format_func=lambda value: (
            value if value == "Все документы" else _label(DOC_TYPE_LABELS, value, value)
        ),
        key="tasks-document-filter",
    )

    def matches_filters(task: dict) -> bool:
        if is_head:
            if role_filter == "Не назначена" and task["responsible_role"] is not None:
                return False
            if role_filter not in {"Все роли", "Не назначена"} and task["responsible_role"] != role_filter:
                return False
        if document_filter != "Все документы" and task["document_type"] != document_filter:
            return False
        return True

    filtered = [task for task in rows if matches_filters(task)]
    open_tasks = [task for task in filtered if task["status"] == "open"]
    resolved_tasks = [task for task in filtered if task["status"] == "resolved"]
    st.caption(
        "Открытые задачи сохраняются, пока повторная проверка не устранит несоответствие."
    )
    task_tab_labels = {
        "open": f"Открытые · {len(open_tasks)}",
        "resolved": f"Завершённые · {len(resolved_tasks)}",
    }
    task_tab = st.segmented_control(
        "Статус задач",
        options=list(task_tab_labels),
        default="open",
        format_func=task_tab_labels.__getitem__,
        key="tasks-status-tab",
        label_visibility="collapsed",
    )

    def render_task_table(
        task_rows: list[dict], status: str, empty_text: str
    ) -> None:
        if not task_rows:
            st.info(empty_text)
            return
        table_key = (
            f"tasks-{status}-table-{role_filter}-{document_filter}"
        )

        def open_selected_shipment() -> None:
            _handle_task_selection(
                task_rows, st.session_state[table_key].selection.rows
            )

        st.dataframe(
            [
                {
                    "Отправка": task["shipment_id"],
                    "Контейнер": task["container_number"],
                    "Документ": _label(
                        DOC_TYPE_LABELS, task["document_type"], "Не указан"
                    ),
                    "Проблема": _task_problem_description(task),
                    "Ответственная роль": _label(
                        ROLE_LABELS, task["responsible_role"], "Не назначена"
                    ),
                    "Статус": TASK_STATUS_LABELS[task["status"]],
                    "Создана": _shipment_date(task["created_at"]),
                }
                for task in task_rows
            ],
            width="stretch",
            hide_index=True,
            key=table_key,
            on_select=open_selected_shipment,
            selection_mode="single-row",
        )

    if task_tab == "resolved":
        render_task_table(
            resolved_tasks, "resolved", "Завершённых задач нет."
        )
    else:
        render_task_table(
            open_tasks, "open", "Открытых задач по заданным фильтрам нет."
        )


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

_DEFAULT_PROFILE_AVATAR = """
<svg class="profile-avatar-default" viewBox="0 0 136 136" role="img"
     aria-label="Изображение сотрудника по умолчанию" xmlns="http://www.w3.org/2000/svg">
  <circle cx="68" cy="68" r="67" fill="#EEF3F8"/>
  <circle cx="68" cy="49" r="24" fill="#AEBFD1"/>
  <path d="M22 124c4-25 22-39 46-39s42 14 46 39" fill="#7F96AE"/>
</svg>
"""


def _save_profile_photo_upload(username: str, widget_key: str) -> None:
    uploaded_file = st.session_state.get(widget_key)
    if uploaded_file is None:
        return
    try:
        profile.save_profile_photo(
            username, uploaded_file.getvalue(), uploaded_file.type
        )
    except profile.ProfilePhotoStorageConfigurationError as error:
        st.session_state.profile_photo_error = str(error)
    except ValueError as error:
        st.session_state.profile_photo_error = str(error)
    except OSError:
        st.session_state.profile_photo_error = (
            "Не удалось сохранить фото. Проверьте подключение и доступность "
            "постоянного диска."
        )
    else:
        st.session_state.pop("profile_photo_error", None)
        st.session_state.profile_photo_upload_open = False
        st.session_state.profile_photo_widget_nonce = (
            st.session_state.get("profile_photo_widget_nonce", 0) + 1
        )
        st.session_state.profile_photo_notice = "Фото профиля обновлено."


def _open_profile_photo_upload() -> None:
    st.session_state.profile_photo_upload_open = True


def _cancel_profile_photo_upload() -> None:
    st.session_state.profile_photo_upload_open = False
    st.session_state.profile_photo_widget_nonce = (
        st.session_state.get("profile_photo_widget_nonce", 0) + 1
    )


def _delete_profile_photo(username: str) -> None:
    try:
        profile.delete_profile_photo(username)
    except profile.ProfilePhotoStorageConfigurationError as error:
        st.session_state.profile_photo_error = str(error)
    except OSError:
        st.session_state.profile_photo_error = (
            "Не удалось удалить фото. Проверьте доступность постоянного диска."
        )
    else:
        st.session_state.profile_photo_widget_nonce = (
            st.session_state.get("profile_photo_widget_nonce", 0) + 1
        )
        st.session_state.profile_photo_upload_open = False
        st.session_state.profile_photo_notice = (
            "Фото удалено. Отображается изображение по умолчанию."
        )


def render_profile(connection: sqlite3.Connection, user: dict) -> None:
    st.title("Профиль")
    st.markdown(
        '<div class="page-sub">Данные сотрудника и настройки учётной записи</div>',
        unsafe_allow_html=True,
    )

    profile_photo = None
    photo_storage_error = None
    try:
        profile_photo = profile.get_profile_photo(user["username"])
    except profile.ProfilePhotoStorageConfigurationError as error:
        photo_storage_error = str(error)
    except OSError:
        photo_storage_error = (
            "Не удалось прочитать фото. Проверьте подключение и доступность "
            "постоянного диска."
        )

    with st.container(border=True, key="profile-header-card"):
        photo_col, identity_col = st.columns([1, 4], vertical_alignment="center")
        with photo_col:
            if profile_photo:
                st.image(profile_photo, width=136)
                st.caption("Ваше фото")
            else:
                st.markdown(_DEFAULT_PROFILE_AVATAR, unsafe_allow_html=True)
                st.caption("Изображение по умолчанию")
        with identity_col:
            st.markdown(
                f'<div class="profile-header-name">'
                f'{html.escape(profile.display_name(user))}</div>'
                f'<div class="profile-header-role">'
                f'{html.escape(_label(ROLE_LABELS, user["role"], "Сотрудник"))}'
                "</div>",
                unsafe_allow_html=True,
            )
            widget_nonce = st.session_state.get("profile_photo_widget_nonce", 0)
            photo_widget_key = (
                f"profile-photo-upload-{user['username']}-{widget_nonce}"
            )
            if photo_storage_error:
                st.error(photo_storage_error)
            elif st.session_state.get("profile_photo_upload_open", False):
                st.file_uploader(
                    "Выберите изображение",
                    type=["jpg", "jpeg", "png"],
                    key=photo_widget_key,
                    help="JPG, JPEG или PNG. Максимальный размер — 2 МБ.",
                    on_change=_save_profile_photo_upload,
                    args=(user["username"], photo_widget_key),
                )
                st.button(
                    "Отмена",
                    key="profile-cancel-photo-upload",
                    on_click=_cancel_profile_photo_upload,
                )
            else:
                st.button(
                    "Изменить фото" if profile_photo else "Загрузить фото",
                    key="profile-open-photo-upload",
                    on_click=_open_profile_photo_upload,
                )
            if profile_photo:
                st.button(
                    "Удалить фото",
                    key="profile-delete-photo",
                    on_click=_delete_profile_photo,
                    args=(user["username"],),
                )

            photo_error = st.session_state.pop("profile_photo_error", None)
            photo_notice = st.session_state.pop("profile_photo_notice", None)
            if photo_error:
                st.error(photo_error)
            if photo_notice:
                st.success(photo_notice)

    with st.container(border=True, key="profile-account-card"):
        st.subheader("Данные учётной записи")
        with st.form("profile-account-form"):
            new_name = st.text_input(
                "Имя сотрудника",
                value=user["display_name"] or "",
                placeholder=profile.UNKNOWN_NAME,
            )
            login_col, role_col = st.columns(2)
            login_col.text_input("Логин", value=user["username"], disabled=True)
            role_col.text_input(
                "Роль",
                value=_label(ROLE_LABELS, user["role"]),
                disabled=True,
            )
            saved = st.form_submit_button("Сохранить имя", type="primary")
        if saved:
            clean_name = new_name.strip()
            if not clean_name:
                st.error("Укажите имя сотрудника.")
            else:
                profile.set_display_name(connection, user["username"], clean_name)
                user["display_name"] = clean_name
                st.session_state.user = user
                st.session_state.flash = "Имя сотрудника успешно обновлено."
                st.rerun()

    security_col, permissions_col = st.columns([1, 1])
    with security_col:
        with st.container(border=True, key="profile-security-card"):
            st.subheader("Безопасность")
            st.markdown(
                '<div class="profile-section-note">'
                'Пароль хранится в виде защищённого хеша.</div>',
                unsafe_allow_html=True,
            )
            if not st.session_state.get("profile_password_form_open"):
                if st.button("Изменить пароль", key="profile-open-password-form"):
                    st.session_state.profile_password_form_open = True
                    st.rerun()
            else:
                if st.button("Отмена", key="profile-cancel-password-form"):
                    st.session_state.profile_password_form_open = False
                    st.rerun()

                st.caption("Новый пароль должен содержать не менее 12 символов.")
                with st.form("profile-password-form", clear_on_submit=True):
                    current_password = st.text_input(
                        "Текущий пароль", type="password"
                    )
                    new_password = st.text_input(
                        "Новый пароль", type="password"
                    )
                    confirm_password = st.text_input(
                        "Повторите новый пароль", type="password"
                    )
                    password_submitted = st.form_submit_button(
                        "Сохранить новый пароль", type="primary"
                    )

                if password_submitted:
                    if not current_password or not new_password or not confirm_password:
                        st.error("Заполните все поля.")
                    elif auth.authenticate(
                        connection, user["username"], current_password
                    ) is None:
                        st.error("Текущий пароль указан неверно.")
                    elif new_password != confirm_password:
                        st.error("Новый пароль и подтверждение не совпадают.")
                    elif not new_password.strip():
                        st.error("Новый пароль не может состоять только из пробелов.")
                    elif len(new_password) < 12:
                        st.error("Новый пароль должен содержать не менее 12 символов.")
                    elif new_password == current_password:
                        st.error("Новый пароль должен отличаться от текущего.")
                    else:
                        auth.set_password(
                            connection, user["username"], new_password
                        )
                        st.session_state.profile_password_form_open = False
                        st.session_state.flash = "Пароль успешно изменён."
                        st.rerun()

    with permissions_col:
        with st.container(border=True, key="profile-permissions-card"):
            st.subheader("Ваши возможности")
            allowed_screens = ROLE_NAV[user["role"]]
            accessible_sections = [
                _label(SCREEN_LABELS, screen, screen) for screen in allowed_screens
            ]
            st.markdown(
                "**Доступные разделы:** " + " · ".join(accessible_sections)
            )

            editable_documents = [
                _label(DOC_TYPE_LABELS, row["document_type"], row["document_type"])
                for row in connection.execute(
                    """
                    SELECT document_type
                    FROM document_types
                    WHERE owner_role = ? AND editable = 1
                    ORDER BY document_type
                    """,
                    (user["role"],),
                )
            ]
            if editable_documents:
                st.markdown(
                    "**Редактирование документов:** "
                    + ", ".join(editable_documents)
                    + "."
                )
            else:
                st.markdown("**Редактирование документов:** недоступно.")
            if "dispatch" in allowed_screens:
                st.markdown(
                    "**Подтверждение отправки:** доступно для готовых отправок."
                )
            if user["role"] == dispatch.DISPATCH_ROLE:
                st.markdown("**Проверка:** доступен запуск проверки всех отправок.")

    if st.button("Выйти из системы"):
        for key in (
            "user", "screen", "selected_shipment", "flash", "nav_radio",
            "active_record_dialog",
            "doc_selected", "profile_password_form_open", "profile_photo_error",
            "profile_photo_notice", "profile_photo_widget_nonce",
            "profile_photo_upload_open",
        ):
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
    "tasks": render_tasks,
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

        tasks.backfill_existing_findings(connection)
        _sidebar(connection, user)
        st.info(
    "Учебные данные / Educational data. Отправки, партии, покупатели и документы вымышлены. "
    "Shipments, batches, buyers and documents are fictional; product, route and tariff references come from public sources."
)
        flash = st.session_state.pop("flash", None)
        if flash:
            st.success(flash)

        screen = st.session_state.get("screen") or ROLE_NAV[user["role"]][0]
        if not _can_access(user["role"], screen):
            screen = ROLE_NAV[user["role"]][0]
        RENDERERS[screen](connection, user)
        if st.session_state.get("active_record_dialog"):
            _render_active_record_dialog(user["username"])
    finally:
        connection.close()


if __name__ == "__main__":
    main()
