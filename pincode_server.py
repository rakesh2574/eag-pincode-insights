"""Indian Pincode Insights — MCP server.

Exposes three categories of tools to an LLM agent over stdio:

1. Internet tools  — postal lookup, weather, Wikipedia summary
2. File CRUD tools — sandboxed to ./reports/
3. Prefab UI tool  — renders a beautiful dashboard and serves it locally

Run standalone:
    python pincode_server.py

Inspect with the MCP dev UI:
    mcp dev pincode_server.py
"""

from __future__ import annotations

import json
import math
import os
import re
import socket
import threading
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import requests
from mcp.server.fastmcp import FastMCP

# ─────────────────────────────────────────────────────────────────────────
# Paths & sandboxing
# ─────────────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
REPORTS_DIR = PROJECT_ROOT / "reports"
DASHBOARD_DIR = PROJECT_ROOT / "prefab_ui"
REPORTS_DIR.mkdir(exist_ok=True)
DASHBOARD_DIR.mkdir(exist_ok=True)

DEFAULT_PORT = int(os.environ.get("DASHBOARD_PORT", "7777"))
USER_AGENT = "PincodeInsightsAgent/1.0 (https://github.com/; demo)"

mcp = FastMCP("pincode-insights")


# ─────────────────────────────────────────────────────────────────────────
# Internet tools
# ─────────────────────────────────────────────────────────────────────────
@mcp.tool()
def lookup_pincode(pincode: str) -> dict:
    """Look up an Indian 6-digit pincode using the free postalpincode.in API.

    Returns district, state, country, and a list of post offices serving
    the pincode. No authentication required.
    """
    pincode = str(pincode).strip()
    if not re.fullmatch(r"\d{6}", pincode):
        return {"ok": False, "error": f"Invalid pincode: {pincode!r} (must be 6 digits)"}

    url = f"https://api.postalpincode.in/pincode/{pincode}"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
    resp.raise_for_status()
    payload = resp.json()
    if not payload or payload[0].get("Status") != "Success":
        msg = payload[0].get("Message", "Unknown error") if payload else "Empty response"
        return {"ok": False, "error": msg, "pincode": pincode}

    offices = payload[0].get("PostOffice") or []
    primary = offices[0] if offices else {}
    return {
        "ok": True,
        "pincode": pincode,
        "district": primary.get("District"),
        "state": primary.get("State"),
        "country": primary.get("Country", "India"),
        "region": primary.get("Region"),
        "division": primary.get("Division"),
        "circle": primary.get("Circle"),
        "area_name": primary.get("Name"),
        "post_office_count": len(offices),
        "post_offices": [
            {
                "name": o.get("Name"),
                "branch_type": o.get("BranchType"),
                "delivery_status": o.get("DeliveryStatus"),
                "block": o.get("Block"),
            }
            for o in offices
        ],
    }


@lru_cache(maxsize=64)
def _geocode(place: str) -> tuple[float, float, str] | None:
    """Resolve a place name to (lat, lon, label) via Open-Meteo geocoding.

    Tries the original spelling, then a normalized variant (e.g. "Angamally"
    → "Angamaly") since postalpincode.in often uses a different transliteration
    than the geocoder/Wikipedia.
    """
    url = "https://geocoding-api.open-meteo.com/v1/search"
    for candidate in _name_variants(place):
        resp = requests.get(
            url,
            params={"name": candidate, "count": 1, "language": "en", "format": "json"},
            headers={"User-Agent": USER_AGENT},
            timeout=15,
        )
        resp.raise_for_status()
        results = resp.json().get("results") or []
        if results:
            r = results[0]
            label = ", ".join(filter(None, [r.get("name"), r.get("admin1"), r.get("country")]))
            return float(r["latitude"]), float(r["longitude"]), label
    return None


def _name_variants(name: str) -> list[str]:
    """Generate a small list of likely spelling variants for an Indian place name.

    Indian place names are transliterated inconsistently across sources;
    a handful of mechanical normalizations covers most common drift.
    """
    name = name.strip()
    if not name:
        return []
    seen, out = set(), []
    def add(v: str) -> None:
        v = v.strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    add(name)
    # double-l → single-l (Angamally → Angamaly), trailing -lly → -ly
    add(re.sub(r"lly\b", "ly", name))
    add(name.replace("ll", "l"))
    # double-vowels collapse (e.g. "Aluvaa" → "Aluva")
    add(re.sub(r"([aeiou])\1+", r"\1", name, flags=re.I))
    # title-case
    add(name.title())
    return out


@mcp.tool()
def get_area_weather(pincode: str) -> dict:
    """Get current weather for the area associated with a pincode.

    Uses the postalpincode.in lookup to find the city/district name, then
    queries Open-Meteo (free, no API key) for current conditions.
    """
    info = lookup_pincode(pincode)
    if not info.get("ok"):
        return {"ok": False, "error": f"Pincode lookup failed: {info.get('error')}"}

    candidates = [info.get("area_name"), info.get("district"), info.get("state")]
    geo = next((_geocode(c) for c in candidates if c), None)
    if not geo:
        return {"ok": False, "error": "Could not geocode area for this pincode"}
    lat, lon, label = geo

    wx = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,"
            "weather_code,wind_speed_10m,precipitation",
            "timezone": "Asia/Kolkata",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=15,
    )
    wx.raise_for_status()
    cur = wx.json().get("current", {})
    return {
        "ok": True,
        "location": label,
        "latitude": lat,
        "longitude": lon,
        "temperature_c": cur.get("temperature_2m"),
        "feels_like_c": cur.get("apparent_temperature"),
        "humidity_pct": cur.get("relative_humidity_2m"),
        "wind_kmh": cur.get("wind_speed_10m"),
        "precipitation_mm": cur.get("precipitation"),
        "condition": _wmo_to_text(cur.get("weather_code")),
        "observed_at": cur.get("time"),
    }


def _wmo_to_text(code: int | None) -> str:
    """Translate an Open-Meteo WMO weather code to a short label."""
    if code is None:
        return "Unknown"
    table = {
        0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
        45: "Fog", 48: "Rime fog",
        51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
        61: "Light rain", 63: "Rain", 65: "Heavy rain",
        71: "Light snow", 73: "Snow", 75: "Heavy snow",
        80: "Rain showers", 81: "Heavy showers", 82: "Violent showers",
        95: "Thunderstorm", 96: "Thunderstorm w/ hail", 99: "Severe thunderstorm",
    }
    return table.get(int(code), f"Code {code}")


@mcp.tool()
def get_wikipedia_summary(place_name: str) -> dict:
    """Fetch a short Wikipedia summary for a place using the REST API.

    No authentication required. Tries a few spelling/title variants
    before giving up, since Indian place names transliterate inconsistently.
    """
    place = str(place_name).strip()
    if not place:
        return {"ok": False, "error": "place_name is empty"}

    tried: list[str] = []
    for candidate in _name_variants(place):
        tried.append(candidate)
        title = candidate.replace(" ", "_")
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
        if resp.status_code == 404:
            continue
        resp.raise_for_status()
        data = resp.json()
        if data.get("type") == "disambiguation":
            continue
        return {
            "ok": True,
            "title": data.get("title"),
            "description": data.get("description"),
            "extract": data.get("extract"),
            "page_url": (data.get("content_urls") or {}).get("desktop", {}).get("page"),
            "thumbnail": (data.get("thumbnail") or {}).get("source"),
            "type": data.get("type"),
            "matched_variant": candidate,
        }
    return {"ok": False, "error": f"No Wikipedia page found (tried: {', '.join(tried)})"}


# ─────────────────────────────────────────────────────────────────────────
# Nearby-places tools (OpenStreetMap Overpass API — free, no auth)
# ─────────────────────────────────────────────────────────────────────────
OVERPASS_URL = "https://overpass-api.de/api/interpreter"


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two lat/lon points in kilometres."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def _resolve_pincode_geo(pincode: str) -> tuple[float, float, dict] | None:
    """Resolve a pincode to (lat, lon, postal_dict) — shared by all nearby tools."""
    info = lookup_pincode(pincode)
    if not info.get("ok"):
        return None
    for cand in (info.get("area_name"), info.get("district"), info.get("state")):
        if cand:
            geo = _geocode(cand)
            if geo:
                lat, lon, _ = geo
                return lat, lon, info
    return None


def _overpass_query(body: str) -> list[dict]:
    """POST a raw Overpass QL body, return the elements array (or empty).

    Uses a tight 25 s timeout so a single slow query doesn't stall the
    whole agent loop. Tools wrap this in their own try/except.
    """
    resp = requests.post(
        OVERPASS_URL,
        data={"data": body},
        headers={"User-Agent": USER_AGENT},
        timeout=25,
    )
    resp.raise_for_status()
    return resp.json().get("elements", []) or []


def _node_centre(el: dict) -> tuple[float, float] | None:
    """Extract a (lat, lon) point from any Overpass element (node, way, relation)."""
    if "lat" in el and "lon" in el:
        return float(el["lat"]), float(el["lon"])
    centre = el.get("center")
    if centre and "lat" in centre and "lon" in centre:
        return float(centre["lat"]), float(centre["lon"])
    return None


def _nearby(
    pincode: str,
    radius_km: int,
    overpass_filter: str,
    *,
    label: str,
    limit: int = 10,
) -> dict:
    """Generic nearby-POI lookup driven by an Overpass filter expression."""
    pin = str(pincode).strip()
    if not re.fullmatch(r"\d{6}", pin):
        return {"ok": False, "error": f"Invalid pincode: {pin!r}"}
    geo = _resolve_pincode_geo(pin)
    if not geo:
        return {"ok": False, "error": "Could not geocode pincode"}
    lat, lon, _ = geo
    radius_m = max(1, int(radius_km)) * 1000

    body = (
        f"[out:json][timeout:30];\n"
        f"(\n"
        f"  {overpass_filter.format(lat=lat, lon=lon, r=radius_m)}\n"
        f");\n"
        f"out center tags;"
    )
    try:
        elements = _overpass_query(body)
    except requests.RequestException as exc:
        return {"ok": False, "error": f"Overpass request failed: {exc}"}

    items: list[dict] = []
    seen: set[str] = set()
    for el in elements:
        tags = el.get("tags") or {}
        name = tags.get("name") or tags.get("name:en")
        if not name:
            continue
        key = name.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        pt = _node_centre(el)
        if not pt:
            continue
        kind = tags.get("tourism") or tags.get("railway") or tags.get("amenity") \
            or tags.get("aeroway") or tags.get("station") or "—"
        items.append({
            "name": name,
            "kind": kind,
            "distance_km": _haversine_km(lat, lon, pt[0], pt[1]),
            "lat": pt[0],
            "lon": pt[1],
        })
    items.sort(key=lambda x: x["distance_km"])
    items = items[:limit]
    return {
        "ok": True,
        "category": label,
        "pincode": pin,
        "radius_km": radius_km,
        "centre": {"lat": lat, "lon": lon},
        "count": len(items),
        "items": items,
    }


@mcp.tool()
def get_tourist_attractions(pincode: str, radius_km: int = 15) -> dict:
    """List notable tourist attractions near an Indian pincode.

    Pulls museums, viewpoints, attractions, temples, forts, and similar
    points-of-interest from OpenStreetMap within the given radius.
    """
    flt = (
        'node["tourism"~"attraction|museum|viewpoint|gallery|zoo|theme_park"]'
        '(around:{r},{lat},{lon});'
        'way["tourism"~"attraction|museum|viewpoint|gallery|zoo|theme_park"]'
        '(around:{r},{lat},{lon});'
        'node["historic"~"monument|memorial|fort|castle|ruins"]'
        '(around:{r},{lat},{lon});'
        'way["historic"~"monument|memorial|fort|castle|ruins"]'
        '(around:{r},{lat},{lon});'
    )
    return _nearby(pincode, radius_km, flt, label="tourist")


@mcp.tool()
def get_railway_stations(pincode: str, radius_km: int = 25) -> dict:
    """List nearby railway stations (excluding metro/subway)."""
    flt = (
        'node["railway"="station"]["station"!="subway"]'
        '(around:{r},{lat},{lon});'
        'way["railway"="station"]["station"!="subway"]'
        '(around:{r},{lat},{lon});'
    )
    return _nearby(pincode, radius_km, flt, label="railway")


@mcp.tool()
def get_metro_stations(pincode: str, radius_km: int = 25) -> dict:
    """List nearby metro / subway stations."""
    flt = (
        'node["station"="subway"](around:{r},{lat},{lon});'
        'node["railway"="station"]["station"="subway"](around:{r},{lat},{lon});'
    )
    return _nearby(pincode, radius_km, flt, label="metro")


@mcp.tool()
def get_bus_stations(pincode: str, radius_km: int = 15) -> dict:
    """List nearby bus stations (terminals/stands, not every roadside stop)."""
    flt = (
        'node["amenity"="bus_station"](around:{r},{lat},{lon});'
        'way["amenity"="bus_station"](around:{r},{lat},{lon});'
    )
    return _nearby(pincode, radius_km, flt, label="bus")


@mcp.tool()
def get_airports(pincode: str, radius_km: int = 100) -> dict:
    """List airports/aerodromes near the pincode (default 100 km)."""
    flt = (
        'node["aeroway"~"aerodrome|international_airport"]'
        '(around:{r},{lat},{lon});'
        'way["aeroway"~"aerodrome|international_airport"]'
        '(around:{r},{lat},{lon});'
    )
    return _nearby(pincode, radius_km, flt, label="airport")


# ─────────────────────────────────────────────────────────────────────────
# File CRUD tools (sandboxed to reports/)
# ─────────────────────────────────────────────────────────────────────────
def _safe_path(filename: str) -> Path:
    """Resolve a filename strictly inside REPORTS_DIR — no traversal."""
    name = str(filename).strip()
    if not name or name in {".", ".."}:
        raise ValueError("filename is empty or invalid")
    if "/" in name or "\\" in name or name.startswith("."):
        raise ValueError(f"filename {name!r} must be a plain file (no paths or dotfiles)")
    candidate = (REPORTS_DIR / name).resolve()
    try:
        candidate.relative_to(REPORTS_DIR.resolve())
    except ValueError:
        raise ValueError(f"path traversal blocked: {name!r}")
    return candidate


@mcp.tool()
def save_report(filename: str, content: str) -> str:
    """Create or overwrite a report file inside ./reports/.

    Filename must be a plain file (no slashes, no leading dot).
    """
    path = _safe_path(filename)
    path.write_text(content, encoding="utf-8")
    return f"Saved {len(content)} chars to {path.relative_to(PROJECT_ROOT)}"


@mcp.tool()
def read_report(filename: str) -> str:
    """Read a report file from ./reports/ and return its contents."""
    path = _safe_path(filename)
    if not path.exists():
        return f"ERROR: {path.name} does not exist"
    return path.read_text(encoding="utf-8")


@mcp.tool()
def append_to_report(filename: str, content: str) -> str:
    """Append content to an existing report (creates the file if missing)."""
    path = _safe_path(filename)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(content)
    return f"Appended {len(content)} chars to {path.relative_to(PROJECT_ROOT)}"


@mcp.tool()
def list_reports() -> list[str]:
    """List all files currently inside ./reports/."""
    return sorted(p.name for p in REPORTS_DIR.iterdir() if p.is_file() and p.name != ".gitkeep")


@mcp.tool()
def delete_report(filename: str) -> str:
    """Delete a report file from ./reports/."""
    path = _safe_path(filename)
    if not path.exists():
        return f"ERROR: {path.name} does not exist"
    path.unlink()
    return f"Deleted {path.relative_to(PROJECT_ROOT)}"


# ─────────────────────────────────────────────────────────────────────────
# Prefab UI tool — render a dashboard
# ─────────────────────────────────────────────────────────────────────────
_server_state: dict[str, Any] = {"thread": None, "port": None}


def _free_port(preferred: int) -> int:
    """Pick a free port, preferring the requested one."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def _ensure_dashboard_server() -> int:
    """Spin up a tiny static HTTP server for prefab_ui/ if not already running."""
    if _server_state["thread"] and _server_state["thread"].is_alive():
        return _server_state["port"]
    port = _free_port(DEFAULT_PORT)

    class _Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(DASHBOARD_DIR), **kw)
        def log_message(self, *a, **kw):  # quiet
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True, name="prefab-http")
    thread.start()
    _server_state.update(thread=thread, port=port, httpd=httpd)
    return port


_POSTAL_KEYS = {
    "pincode", "district", "state", "country", "region", "division",
    "circle", "area_name", "post_office_count", "post_offices",
}
_WIKI_ALIASES = ("wiki", "wikipedia", "wikipedia_summary", "summary")
_NEARBY_CATEGORIES = ("tourist", "railway", "metro", "bus", "airport")
_NEARBY_ALIASES = {
    "tourist": ("tourist", "tourist_attractions", "attractions", "tourism"),
    "railway": ("railway", "railway_stations", "trains", "rail"),
    "metro":   ("metro", "metro_stations", "subway"),
    "bus":     ("bus", "bus_stations", "bus_stands"),
    "airport": ("airport", "airports", "aerodromes"),
}


def _normalize_report_data(
    report_data: dict,
) -> tuple[str, dict, dict, dict, dict[str, dict]]:
    """Coerce flexible input shapes into (pincode, postal, weather, wiki, nearby).

    Accepts the canonical nested form
    `{"postal": {...}, "weather": {...}, "wiki": {...}, "nearby": {...}}`
    AND a flat form where postal fields live at the top level. Also
    tolerates several aliases for the wiki and nearby-category keys.
    """
    if not isinstance(report_data, dict):
        report_data = {}

    # Wiki: try several aliases.
    wiki: dict = {}
    for key in _WIKI_ALIASES:
        candidate = report_data.get(key)
        if isinstance(candidate, dict) and candidate:
            wiki = dict(candidate)
            break

    # Weather: explicit nested key wins; else infer from a top-level dict.
    weather_raw = report_data.get("weather")
    weather = dict(weather_raw) if isinstance(weather_raw, dict) else {}

    # Postal: explicit nested key wins; else lift the known flat fields up.
    postal_raw = report_data.get("postal")
    if isinstance(postal_raw, dict) and postal_raw:
        postal = dict(postal_raw)
    else:
        postal = {k: v for k, v in report_data.items() if k in _POSTAL_KEYS}

    # Nearby: dict with five keys, OR each category surfaced flat.
    nearby_raw = report_data.get("nearby") if isinstance(report_data.get("nearby"), dict) else {}
    nearby: dict[str, dict] = {}
    for cat in _NEARBY_CATEGORIES:
        candidate = nearby_raw.get(cat)
        if not (isinstance(candidate, dict) and candidate):
            for alias in _NEARBY_ALIASES[cat]:
                v = report_data.get(alias)
                if isinstance(v, dict) and v:
                    candidate = v
                    break
                if isinstance(v, list):  # bare list of items
                    candidate = {"ok": True, "items": v, "count": len(v)}
                    break
        nearby[cat] = dict(candidate) if isinstance(candidate, dict) else {}

    # Promote ok=True if dicts have real content but no flag.
    if weather and "ok" not in weather and any(
        weather.get(k) is not None for k in ("temperature_c", "condition", "humidity_pct")
    ):
        weather["ok"] = True
    if wiki and "ok" not in wiki and any(
        wiki.get(k) for k in ("extract", "title", "description")
    ):
        wiki["ok"] = True
    if postal and "ok" not in postal and (postal.get("district") or postal.get("area_name")):
        postal["ok"] = True
    for cat, blob in nearby.items():
        if blob and "ok" not in blob and blob.get("items"):
            blob["ok"] = True

    pincode = (
        report_data.get("pincode")
        or postal.get("pincode")
        or "unknown"
    )
    return str(pincode), postal, weather, wiki, nearby


@mcp.tool()
def render_pincode_dashboard(report_data: dict) -> str:
    """Render the dashboard for a pincode and return its URL.

    `report_data` should combine the results of the internet tools.
    Two shapes are accepted:

    Canonical (preferred):
        {"pincode": "683572",
         "postal":  <lookup_pincode result>,
         "weather": <get_area_weather result>,
         "wiki":    <get_wikipedia_summary result>,
         "nearby":  {"tourist": <get_tourist_attractions result>,
                     "railway": <get_railway_stations result>,
                     "metro":   <get_metro_stations result>,
                     "bus":     <get_bus_stations result>,
                     "airport": <get_airports result>}}

    Flat (also accepted): postal fields at the top level; wiki under
    `wiki|wikipedia|wikipedia_summary|summary`; nearby categories
    surfaced individually (e.g. `tourist_attractions`, `railway_stations`).

    Writes:
      - prefab_ui/dashboard_<pincode>.html  — pure HTML/CSS, opens anywhere
      - prefab_ui/dashboard_<pincode>.json  — Prefab UI declarative spec

    Both files are saved side-by-side. The HTML is also served from a
    local HTTP server. Returns the dashboard URL.
    """
    from prefab_dashboard import build_dashboard  # local module

    pincode, postal, weather, wiki, nearby = _normalize_report_data(report_data)

    prefab_html, simple_html, spec_json = build_dashboard(
        pincode=pincode, postal=postal, weather=weather, wiki=wiki, nearby=nearby,
    )
    prefab_path = DASHBOARD_DIR / f"dashboard_{pincode}.html"          # PRIMARY: Prefab UI
    simple_path = DASHBOARD_DIR / f"dashboard_{pincode}_simple.html"   # fallback: pure HTML
    json_path   = DASHBOARD_DIR / f"dashboard_{pincode}.json"          # spec
    prefab_path.write_text(prefab_html, encoding="utf-8")
    simple_path.write_text(simple_html, encoding="utf-8")
    json_path.write_text(spec_json, encoding="utf-8")

    port = _ensure_dashboard_server()
    return (
        f"http://127.0.0.1:{port}/{prefab_path.name}"
        f"  (Prefab UI · {len(prefab_html):,} bytes)"
        f"  | static fallback: http://127.0.0.1:{port}/{simple_path.name}"
        f"  | offline files: file://{prefab_path}, file://{simple_path}, file://{json_path}"
    )


# ─────────────────────────────────────────────────────────────────────────
# Entrypoint
# ─────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    mcp.run(transport="stdio")
