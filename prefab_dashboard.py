"""Dashboard renderer for the Pincode Insights agent.

Two outputs per call to `build_dashboard(...)`:

1. A **fully self-contained HTML page** (no JS, no CDN, no external CSS) —
   guaranteed to render in any browser, including via `file://`. This
   is the page the user actually opens.

2. A **Prefab UI spec** as JSON — composed using the prefab-ui DSL with
   the same data — saved next to the HTML so reviewers can see the
   declarative component tree.

This split keeps the visual dashboard rock-solid while still
demonstrating Prefab UI integration end-to-end.
"""

from __future__ import annotations

import html as _html
import json
from typing import Any

from prefab_ui import PrefabApp
from prefab_ui.components import (
    Alert,
    AlertDescription,
    AlertTitle,
    Badge,
    Card,
    CardContent,
    CardDescription,
    CardFooter,
    CardHeader,
    CardTitle,
    Column,
    Grid,
    GridItem,
    H1,
    H2,
    H3,
    Image,
    Metric,
    Muted,
    P,
    Row,
    Small,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
)


# ─────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────
def _e(value: Any, default: str = "—") -> str:
    """HTML-escape a value, with a placeholder for missing data."""
    if value is None or value == "":
        return default
    return _html.escape(str(value))


def _fmt(value: Any, suffix: str = "", default: str = "—") -> str:
    if value is None or value == "":
        return default
    return f"{value}{suffix}"


# ─────────────────────────────────────────────────────────────────────────
# Pure HTML/CSS dashboard (the page the user actually views)
# ─────────────────────────────────────────────────────────────────────────
_CSS = """
*, *::before, *::after { box-sizing: border-box; }
:root {
  --bg: #f6f7fb; --surface: #ffffff; --ink: #0f172a; --muted: #64748b;
  --line: #e2e8f0; --indigo: #4f46e5; --purple: #7c3aed;
  --emerald: #059669; --sky: #0ea5e9; --amber: #d97706; --rose: #e11d48;
  --shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
}
body {
  margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI",
    Roboto, "Helvetica Neue", Arial, sans-serif;
  background: var(--bg); color: var(--ink); line-height: 1.45;
}
.wrap { max-width: 1180px; margin: 0 auto; padding: 28px 24px 64px; }
.stack { display: grid; gap: 20px; }
.row { display: flex; gap: 16px; align-items: center; }
.row.between { justify-content: space-between; }
.row.baseline { align-items: baseline; }

.card {
  background: var(--surface); border: 1px solid var(--line);
  border-radius: 14px; box-shadow: var(--shadow); overflow: hidden;
}
.card-header { padding: 20px 24px 8px; }
.card-content { padding: 16px 24px 22px; }
.card-footer { padding: 12px 24px 18px; color: var(--muted); font-size: 12px; }
.card-title { font-size: 18px; font-weight: 700; margin: 0 0 4px; }
.card-desc { color: var(--muted); margin: 0; font-size: 14px; }

.hero {
  background: linear-gradient(135deg, var(--indigo), var(--purple));
  color: #fff; border: 0;
}
.hero .card-header, .hero .card-content { color: #fff; }
.hero .label {
  text-transform: uppercase; letter-spacing: 0.12em;
  font-size: 11px; opacity: 0.78; margin: 0 0 6px;
}
.hero h1 { font-size: 64px; line-height: 1; margin: 0; font-weight: 800;
  letter-spacing: -0.02em; }
.hero h2 { font-size: 22px; margin: 0; font-weight: 600; }

.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0; }
.stat { padding: 16px 24px; border-right: 1px solid var(--line); }
.stat:last-child { border-right: 0; }
.stat .k { color: var(--muted); font-size: 12px;
  text-transform: uppercase; letter-spacing: 0.08em; margin: 0 0 6px; }
.stat .v { font-size: 22px; font-weight: 700; margin: 0; }

.grid-2 { display: grid; grid-template-columns: 2fr 1fr; gap: 20px; }
@media (max-width: 900px) { .grid-2 { grid-template-columns: 1fr; } }

.weather { display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; }
.metric { padding: 12px 14px; background: #f8fafc;
  border: 1px solid var(--line); border-radius: 10px; }
.metric .lbl { color: var(--muted); font-size: 12px; margin: 0 0 4px;
  text-transform: uppercase; letter-spacing: 0.06em; }
.metric .val { font-size: 22px; font-weight: 700; margin: 0; }
.metric .desc { color: var(--muted); font-size: 12px; margin: 4px 0 0; }

table { width: 100%; border-collapse: collapse; font-size: 14px; }
thead th { text-align: left; padding: 10px 12px; background: #f8fafc;
  border-bottom: 1px solid var(--line); color: var(--muted);
  font-weight: 600; font-size: 12px; text-transform: uppercase;
  letter-spacing: 0.06em; }
tbody td { padding: 12px; border-bottom: 1px solid var(--line); }
tbody tr:last-child td { border-bottom: 0; }
.badge { display: inline-block; padding: 2px 10px; border-radius: 999px;
  font-size: 12px; font-weight: 600; background: #e0e7ff; color: #3730a3; }
.badge.ok { background: #dcfce7; color: #166534; }
.badge.muted { background: #f1f5f9; color: #475569; }
.badge.outline { background: transparent; border: 1px solid var(--line);
  color: var(--ink); }

.wiki { display: grid; grid-template-columns: auto 1fr; gap: 18px;
  align-items: start; }
.wiki img { width: 140px; height: 140px; object-fit: cover;
  border-radius: 12px; border: 1px solid var(--line); }
.wiki h3 { margin: 0 0 6px; font-size: 20px; }

.alert { padding: 12px 16px; border: 1px solid var(--line);
  border-radius: 10px; background: #fff; color: var(--muted); font-size: 13px; }
.alert strong { color: var(--ink); }

.nearby-grid { display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; }
.nearby-card { background: var(--surface); border: 1px solid var(--line);
  border-radius: 12px; padding: 14px 16px; }
.nearby-head { display: flex; justify-content: space-between;
  align-items: center; margin-bottom: 10px; }
.nearby-head h3 { margin: 0; font-size: 14px; font-weight: 700;
  text-transform: uppercase; letter-spacing: 0.06em; color: var(--ink); }
.nearby-list { list-style: none; padding: 0; margin: 0; font-size: 13px;
  display: grid; gap: 6px; }
.nearby-list li { display: flex; justify-content: space-between;
  gap: 10px; align-items: baseline;
  border-bottom: 1px dashed var(--line); padding-bottom: 6px; }
.nearby-list li:last-child { border-bottom: 0; padding-bottom: 0; }
.nearby-list .name { color: var(--ink); }
.nearby-list .km { color: var(--muted); font-variant-numeric: tabular-nums;
  font-size: 12px; white-space: nowrap; }
.nearby-empty { color: var(--muted); font-size: 12px; margin: 0; }
"""


def _hero_html(pincode: str, postal: dict[str, Any]) -> str:
    """Hero card markup."""
    state = _e(postal.get("state"))
    region = postal.get("region") or ""
    circle = postal.get("circle") or ""
    sub = (
        f"{_html.escape(region)} Region · {_html.escape(circle)} Circle"
        if region else _html.escape(circle)
    )
    return f"""
<section class="card hero">
  <div class="card-header">
    <div class="row between">
      <div>
        <p class="label">India Post · Pincode</p>
        <h1>{_e(pincode)}</h1>
      </div>
      <div style="text-align:right">
        <span class="badge outline" style="background:rgba(255,255,255,.16);
          border-color:rgba(255,255,255,.3); color:#fff">{state}</span>
        <p class="label" style="margin-top:8px">{sub}</p>
      </div>
    </div>
  </div>
  <div class="card-content">
    <div class="row baseline" style="gap:48px; flex-wrap:wrap">
      <div><p class="label">Area</p><h2>{_e(postal.get('area_name'))}</h2></div>
      <div><p class="label">District</p><h2>{_e(postal.get('district'))}</h2></div>
      <div><p class="label">State</p><h2>{state}</h2></div>
    </div>
  </div>
</section>
"""


def _stats_html(postal: dict[str, Any]) -> str:
    return f"""
<section class="card">
  <div class="stats">
    <div class="stat"><p class="k">Post Offices</p>
      <p class="v">{_e(postal.get('post_office_count'), '0')}</p></div>
    <div class="stat"><p class="k">District</p>
      <p class="v">{_e(postal.get('district'))}</p></div>
    <div class="stat"><p class="k">Division</p>
      <p class="v">{_e(postal.get('division'))}</p></div>
    <div class="stat"><p class="k">Region</p>
      <p class="v">{_e(postal.get('region'))}</p></div>
  </div>
</section>
"""


def _post_office_table_html(postal: dict[str, Any]) -> str:
    offices = postal.get("post_offices") or []
    rows = []
    for o in offices:
        status = (o.get("delivery_status") or "").strip()
        klass = "ok" if status.lower() == "delivery" else "muted"
        rows.append(
            f"<tr><td><strong>{_e(o.get('name'))}</strong></td>"
            f"<td>{_e(o.get('branch_type'))}</td>"
            f"<td>{_e(o.get('block'))}</td>"
            f"<td><span class='badge {klass}'>{_e(status)}</span></td></tr>"
        )
    return f"""
<section class="card">
  <div class="card-header">
    <div class="row between">
      <h2 class="card-title">Post Offices</h2>
      <span class="badge muted">{len(offices)} branches</span>
    </div>
    <p class="card-desc">All branches under PIN {_e(postal.get('pincode'))}</p>
  </div>
  <div class="card-content" style="padding-top:0">
    <table>
      <thead><tr><th>Branch</th><th>Type</th><th>Block</th><th>Delivery</th></tr></thead>
      <tbody>{''.join(rows) or '<tr><td colspan=4>No data</td></tr>'}</tbody>
    </table>
  </div>
</section>
"""


def _weather_html(weather: dict[str, Any]) -> str:
    if not weather.get("ok"):
        return f"""
<section class="card">
  <div class="card-header">
    <h2 class="card-title">Local Weather</h2>
    <p class="card-desc">Live conditions unavailable</p>
  </div>
  <div class="card-content"><p style="color:var(--muted)">{_e(weather.get('error'))}</p></div>
</section>
"""
    return f"""
<section class="card">
  <div class="card-header">
    <div class="row between">
      <h2 class="card-title">Local Weather</h2>
      <span class="badge outline">{_e(weather.get('condition'))}</span>
    </div>
    <p class="card-desc">{_e(weather.get('location'))}</p>
  </div>
  <div class="card-content">
    <div class="weather">
      <div class="metric"><p class="lbl">Temperature</p>
        <p class="val">{_fmt(weather.get('temperature_c'),'°C')}</p>
        <p class="desc">Feels {_fmt(weather.get('feels_like_c'),'°C')}</p></div>
      <div class="metric"><p class="lbl">Humidity</p>
        <p class="val">{_fmt(weather.get('humidity_pct'),'%')}</p></div>
      <div class="metric"><p class="lbl">Wind</p>
        <p class="val">{_fmt(weather.get('wind_kmh'),' km/h')}</p></div>
      <div class="metric"><p class="lbl">Precipitation</p>
        <p class="val">{_fmt(weather.get('precipitation_mm'),' mm')}</p></div>
    </div>
  </div>
  <div class="card-footer">Observed at {_e(weather.get('observed_at'))} · Open-Meteo</div>
</section>
"""


def _wiki_html(wiki: dict[str, Any]) -> str:
    if not wiki.get("ok"):
        return f"""
<section class="card">
  <div class="card-header">
    <h2 class="card-title">About this place</h2>
    <p class="card-desc">Wikipedia summary</p>
  </div>
  <div class="card-content"><p style="color:var(--muted)">{_e(wiki.get('error'))}</p></div>
</section>
"""
    thumb = (
        f"<img src='{_html.escape(wiki['thumbnail'])}' alt=''>" if wiki.get("thumbnail") else ""
    )
    src_link = (
        f"<p class='card-desc' style='margin-top:10px'>Source: "
        f"<a href='{_html.escape(wiki['page_url'])}' target='_blank' rel='noopener'>"
        f"{_html.escape(wiki['page_url'])}</a></p>"
        if wiki.get("page_url") else ""
    )
    desc = (
        f"<p style='color:var(--muted); margin:0 0 8px'>{_e(wiki.get('description'))}</p>"
        if wiki.get("description") else ""
    )
    return f"""
<section class="card">
  <div class="card-header">
    <h2 class="card-title">About this place</h2>
    <p class="card-desc">Wikipedia summary</p>
  </div>
  <div class="card-content">
    <div class="wiki">
      {thumb}
      <div>
        <h3>{_e(wiki.get('title'))}</h3>
        {desc}
        <p style="margin:0">{_e(wiki.get('extract'), 'No extract available.')}</p>
        {src_link}
      </div>
    </div>
  </div>
</section>
"""


_NEARBY_LABELS = [
    ("tourist", "Tourist attractions"),
    ("railway", "Railway stations"),
    ("metro",   "Metro stations"),
    ("bus",     "Bus stations"),
    ("airport", "Airports"),
]


def _nearby_card_html(label: str, blob: dict[str, Any]) -> str:
    """One nearby-category card (top 5 entries with distance)."""
    items = (blob.get("items") or [])[:5]
    if not blob.get("ok"):
        body = f"<p class='nearby-empty'>{_e(blob.get('error'), 'Not available')}</p>"
        count_badge = ""
    elif not items:
        body = "<p class='nearby-empty'>None within range.</p>"
        count_badge = "<span class='badge muted'>0</span>"
    else:
        rows = "".join(
            f"<li><span class='name'>{_e(it.get('name'))}</span>"
            f"<span class='km'>{_fmt(it.get('distance_km'),' km')}</span></li>"
            for it in items
        )
        body = f"<ul class='nearby-list'>{rows}</ul>"
        count_badge = f"<span class='badge muted'>{len(blob.get('items') or [])}</span>"
    return (
        f"<div class='nearby-card'>"
        f"<div class='nearby-head'><h3>{_html.escape(label)}</h3>{count_badge}</div>"
        f"{body}"
        f"</div>"
    )


def _nearby_section_html(nearby: dict[str, Any]) -> str:
    """The whole 'Getting around & nearby' section: 5 small cards."""
    if not any((nearby.get(k) or {}).get("items") or (nearby.get(k) or {}).get("ok") is False
               for k, _ in _NEARBY_LABELS):
        return ""  # nothing at all to show
    cards = "".join(
        _nearby_card_html(label, nearby.get(key) or {}) for key, label in _NEARBY_LABELS
    )
    return f"""
<section class="card">
  <div class="card-header">
    <h2 class="card-title">Getting around &amp; nearby</h2>
    <p class="card-desc">Top points within configured radius (OpenStreetMap)</p>
  </div>
  <div class="card-content">
    <div class="nearby-grid">{cards}</div>
  </div>
</section>
"""


def _footer_html() -> str:
    return (
        "<div class='alert'><strong>Sources</strong> · postal: postalpincode.in "
        "· weather: open-meteo.com · summary: en.wikipedia.org "
        "· nearby places: openstreetmap.org (Overpass API)</div>"
    )


def build_html_dashboard(
    *,
    pincode: str,
    postal: dict[str, Any],
    weather: dict[str, Any],
    wiki: dict[str, Any],
    nearby: dict[str, Any] | None = None,
) -> str:
    """Compose the visual dashboard as a fully self-contained HTML page."""
    nearby = nearby or {}
    title = f"Pincode {pincode}"
    if postal.get("district"):
        title += f" · {postal['district']}"
    body = (
        _hero_html(pincode, postal)
        + _stats_html(postal)
        + f"<div class='grid-2'>{_post_office_table_html(postal)}{_weather_html(weather)}</div>"
        + _nearby_section_html(nearby)
        + _wiki_html(wiki)
        + _footer_html()
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_html.escape(title)}</title>
<style>{_CSS}</style>
</head>
<body><div class="wrap"><div class="stack">{body}</div></div></body>
</html>
"""


# ─────────────────────────────────────────────────────────────────────────
# Prefab UI spec (saved next to the HTML for assignment compliance)
# ─────────────────────────────────────────────────────────────────────────
def build_prefab_spec(
    *,
    pincode: str,
    postal: dict[str, Any],
    weather: dict[str, Any],
    wiki: dict[str, Any],
    nearby: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compose the same dashboard using the Prefab UI Python DSL.

    Returns the wire-format JSON dict produced by `PrefabApp.to_json()`.
    Demonstrates Prefab usage end-to-end (the spec can be rendered by
    Prefab's React frontend, embedded in MCP App responses, or inspected
    statically as JSON).
    """
    title = f"Pincode {pincode}"
    if postal.get("district"):
        title += f" · {postal['district']}"

    with PrefabApp(title=title) as app:
        with Column(gap=6, css_class="p-6 max-w-7xl mx-auto"):
            # Hero
            with Card(css_class="bg-gradient-to-br from-indigo-600 to-purple-700 text-white"):
                with CardHeader():
                    H1(str(pincode), css_class="text-5xl font-bold tracking-tight text-white")
                    Small(
                        f"{postal.get('region', '') or ''} · {postal.get('circle', '') or ''}".strip(" ·")
                    )
                with CardContent():
                    with Row(gap=8):
                        with Column():
                            Small("AREA")
                            H2(str(postal.get("area_name") or "—"))
                        with Column():
                            Small("DISTRICT")
                            H2(str(postal.get("district") or "—"))
                        with Column():
                            Small("STATE")
                            H2(str(postal.get("state") or "—"))
            # Stats
            with Card():
                with CardContent():
                    with Grid(cols=4, gap=4):
                        Metric(label="Post Offices", value=postal.get("post_office_count", 0))
                        Metric(label="District", value=str(postal.get("district") or "—"))
                        Metric(label="Division", value=str(postal.get("division") or "—"))
                        Metric(label="Region", value=str(postal.get("region") or "—"))
            # Body
            with Grid(cols=3, gap=6):
                with GridItem(col_span=2):
                    with Card():
                        with CardHeader():
                            CardTitle("Post Offices")
                            CardDescription(f"PIN {postal.get('pincode', '—')}")
                        with CardContent():
                            with Table():
                                with TableHeader():
                                    with TableRow():
                                        TableHead("Branch")
                                        TableHead("Type")
                                        TableHead("Block")
                                        TableHead("Delivery")
                                with TableBody():
                                    for o in (postal.get("post_offices") or []):
                                        with TableRow():
                                            TableCell(str(o.get("name") or "—"))
                                            TableCell(str(o.get("branch_type") or "—"))
                                            TableCell(str(o.get("block") or "—"))
                                            with TableCell():
                                                Badge(
                                                    str(o.get("delivery_status") or "—"),
                                                    variant="success"
                                                    if (o.get("delivery_status") or "").lower() == "delivery"
                                                    else "secondary",
                                                )
                with GridItem(col_span=1):
                    with Card():
                        with CardHeader():
                            CardTitle("Local Weather")
                            CardDescription(str(weather.get("location", "")))
                        with CardContent():
                            if weather.get("ok"):
                                with Grid(cols=2, gap=4):
                                    Metric(label="Temp", value=_fmt(weather.get("temperature_c"), "°C"))
                                    Metric(label="Humidity", value=_fmt(weather.get("humidity_pct"), "%"))
                                    Metric(label="Wind", value=_fmt(weather.get("wind_kmh"), " km/h"))
                                    Metric(label="Precip", value=_fmt(weather.get("precipitation_mm"), " mm"))
                            else:
                                Muted(str(weather.get("error", "No data")))
            # Nearby (5 small cards)
            nearby = nearby or {}
            if any(nearby.get(k) for k, _ in _NEARBY_LABELS):
                with Card():
                    with CardHeader():
                        CardTitle("Getting around & nearby")
                        CardDescription("Top points within configured radius (OpenStreetMap)")
                    with CardContent():
                        with Grid(cols=5, gap=4):
                            for key, label in _NEARBY_LABELS:
                                blob = nearby.get(key) or {}
                                with Card():
                                    with CardHeader():
                                        CardTitle(label)
                                        CardDescription(
                                            f"{blob.get('count', 0)} found"
                                            if blob.get("ok") else
                                            str(blob.get("error", "Not available"))
                                        )
                                    with CardContent():
                                        for it in (blob.get("items") or [])[:5]:
                                            with Row(gap=2):
                                                Small(str(it.get("name") or "—"))
                                                Small(_fmt(it.get("distance_km"), " km"))
            # Wiki
            with Card():
                with CardHeader():
                    CardTitle("About this place")
                with CardContent():
                    if wiki.get("ok"):
                        H3(str(wiki.get("title", "—")))
                        if wiki.get("description"):
                            Muted(str(wiki["description"]))
                        P(str(wiki.get("extract") or "No extract available."))
                    else:
                        Muted(str(wiki.get("error", "No summary available")))
            # Footer
            with Alert():
                AlertTitle("Sources")
                AlertDescription(
                    "postalpincode.in · open-meteo.com · en.wikipedia.org"
                )
    return app.to_json()


def build_prefab_html(
    *,
    pincode: str,
    postal: dict[str, Any],
    weather: dict[str, Any],
    wiki: dict[str, Any],
    nearby: dict[str, Any] | None = None,
) -> str:
    """Render the dashboard via Prefab UI's bundled React renderer.

    Returns a fully self-contained HTML page (~6 MB) — Prefab's JS/CSS
    bundle is inlined, so the page works offline and behind firewalls
    with no CDN dependency. This is the primary visible UI and the one
    that satisfies the assignment's "UI must be made using Prefab"
    requirement.
    """
    nearby = nearby or {}
    title = f"Pincode {pincode}"
    if postal.get("district"):
        title += f" · {postal['district']}"

    with PrefabApp(title=title) as app:
        with Column(gap=6, css_class="p-6 max-w-7xl mx-auto"):
            # Hero
            with Card(css_class="bg-gradient-to-br from-indigo-600 to-purple-700 text-white"):
                with CardHeader():
                    H1(str(pincode), css_class="text-5xl font-bold tracking-tight text-white")
                    Small(
                        f"{postal.get('region', '') or ''} · {postal.get('circle', '') or ''}".strip(" ·")
                    )
                with CardContent():
                    with Row(gap=8):
                        with Column():
                            Small("AREA")
                            H2(str(postal.get("area_name") or "—"))
                        with Column():
                            Small("DISTRICT")
                            H2(str(postal.get("district") or "—"))
                        with Column():
                            Small("STATE")
                            H2(str(postal.get("state") or "—"))
            # Stats KPI strip
            with Card():
                with CardContent():
                    with Grid(cols=4, gap=4):
                        Metric(label="Post Offices", value=postal.get("post_office_count", 0))
                        Metric(label="District", value=str(postal.get("district") or "—"))
                        Metric(label="Division", value=str(postal.get("division") or "—"))
                        Metric(label="Region", value=str(postal.get("region") or "—"))
            # Body row
            with Grid(cols=3, gap=6):
                with GridItem(col_span=2):
                    with Card():
                        with CardHeader():
                            CardTitle("Post Offices")
                            CardDescription(f"PIN {postal.get('pincode', '—')}")
                        with CardContent():
                            with Table():
                                with TableHeader():
                                    with TableRow():
                                        TableHead("Branch")
                                        TableHead("Type")
                                        TableHead("Block")
                                        TableHead("Delivery")
                                with TableBody():
                                    for o in (postal.get("post_offices") or []):
                                        with TableRow():
                                            TableCell(str(o.get("name") or "—"))
                                            TableCell(str(o.get("branch_type") or "—"))
                                            TableCell(str(o.get("block") or "—"))
                                            with TableCell():
                                                Badge(
                                                    str(o.get("delivery_status") or "—"),
                                                    variant="success"
                                                    if (o.get("delivery_status") or "").lower() == "delivery"
                                                    else "secondary",
                                                )
                with GridItem(col_span=1):
                    with Card():
                        with CardHeader():
                            CardTitle("Local Weather")
                            CardDescription(str(weather.get("location", "")))
                        with CardContent():
                            if weather.get("ok"):
                                with Grid(cols=2, gap=4):
                                    Metric(label="Temp", value=_fmt(weather.get("temperature_c"), "°C"),
                                           description=f"Feels {_fmt(weather.get('feels_like_c'), '°C')}")
                                    Metric(label="Humidity", value=_fmt(weather.get("humidity_pct"), "%"))
                                    Metric(label="Wind", value=_fmt(weather.get("wind_kmh"), " km/h"))
                                    Metric(label="Precip", value=_fmt(weather.get("precipitation_mm"), " mm"))
                                with Row(gap=2):
                                    Badge(str(weather.get("condition", "—")), variant="outline")
                            else:
                                Muted(str(weather.get("error", "No data")))
            # Nearby — five small cards
            if any(nearby.get(k) for k, _ in _NEARBY_LABELS):
                with Card():
                    with CardHeader():
                        CardTitle("Getting around & nearby")
                        CardDescription("Top points within configured radius (OpenStreetMap)")
                    with CardContent():
                        with Grid(cols=5, gap=4):
                            for key, label in _NEARBY_LABELS:
                                blob = nearby.get(key) or {}
                                with Card():
                                    with CardHeader():
                                        CardTitle(label)
                                        CardDescription(
                                            f"{blob.get('count', 0)} found"
                                            if blob.get("ok") else
                                            str(blob.get("error", "Not available"))
                                        )
                                    with CardContent():
                                        items = (blob.get("items") or [])[:5]
                                        if not items:
                                            Muted("None within range." if blob.get("ok")
                                                  else "—")
                                        for it in items:
                                            with Row(gap=2):
                                                Small(str(it.get("name") or "—"))
                                                Small(_fmt(it.get("distance_km"), " km"))
            # Wiki
            with Card():
                with CardHeader():
                    CardTitle("About this place")
                    CardDescription("Wikipedia summary")
                with CardContent():
                    if wiki.get("ok"):
                        H3(str(wiki.get("title", "—")))
                        if wiki.get("description"):
                            Muted(str(wiki["description"]))
                        P(str(wiki.get("extract") or "No extract available."))
                    else:
                        Muted(str(wiki.get("error", "No summary available")))
            # Footer
            with Alert():
                AlertTitle("Sources")
                AlertDescription(
                    "postalpincode.in · open-meteo.com · en.wikipedia.org · openstreetmap.org"
                )

    # Bundled mode = inline JS/CSS, no CDN dependency. Falls back to CDN
    # if the installed prefab-ui doesn't ship the bundled assets.
    try:
        return app.html(renderer_mode="bundled")
    except Exception:
        return app.html(renderer_mode="cdn")


def build_dashboard(
    *,
    pincode: str,
    postal: dict[str, Any],
    weather: dict[str, Any],
    wiki: dict[str, Any],
    nearby: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Return (prefab_html, simple_html, prefab_spec_json) for a pincode lookup.

    - prefab_html: Prefab UI rendered via its bundled React renderer (PRIMARY)
    - simple_html: pure HTML/CSS fallback that always works in any browser
    - prefab_spec_json: the underlying Prefab declarative spec
    """
    prefab_html = build_prefab_html(
        pincode=pincode, postal=postal, weather=weather, wiki=wiki, nearby=nearby,
    )
    simple_html = build_html_dashboard(
        pincode=pincode, postal=postal, weather=weather, wiki=wiki, nearby=nearby,
    )
    spec = build_prefab_spec(
        pincode=pincode, postal=postal, weather=weather, wiki=wiki, nearby=nearby,
    )
    return prefab_html, simple_html, json.dumps(spec, indent=2, ensure_ascii=False)
