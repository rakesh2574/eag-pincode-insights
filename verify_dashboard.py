"""Quick verification script — renders a fully-populated dashboard with
sample data so you can confirm the rendering pipeline is healthy
without depending on the LLM, the network, or anything else.

    python verify_dashboard.py

Writes prefab_ui/preview_dashboard.html and prints the file:// URL.
Open the URL in any browser; the dashboard must render visually with
all six sections populated.
"""

from __future__ import annotations

from pathlib import Path

from prefab_dashboard import build_dashboard

ROOT = Path(__file__).resolve().parent
OUT_PREFAB = ROOT / "prefab_ui" / "preview_dashboard.html"           # Prefab UI (primary)
OUT_SIMPLE = ROOT / "prefab_ui" / "preview_dashboard_simple.html"    # static fallback
SPEC = ROOT / "prefab_ui" / "preview_dashboard.json"

POSTAL = {
    "ok": True, "pincode": "683572", "district": "Ernakulam", "state": "Kerala",
    "country": "India", "region": "Kochi", "division": "Aluva", "circle": "Kerala",
    "area_name": "Angamaly", "post_office_count": 4,
    "post_offices": [
        {"name": "Angamaly", "branch_type": "Sub Post Office",
         "delivery_status": "Delivery", "block": "Angamaly"},
        {"name": "Karukutty", "branch_type": "Branch Post Office",
         "delivery_status": "Delivery", "block": "Angamaly"},
        {"name": "Manjapra", "branch_type": "Branch Post Office",
         "delivery_status": "Non-Delivery", "block": "Angamaly"},
        {"name": "Vappalassery", "branch_type": "Branch Post Office",
         "delivery_status": "Delivery", "block": "Angamaly"},
    ],
}
WEATHER = {
    "ok": True, "location": "Angamaly, Kerala, India",
    "latitude": 10.196, "longitude": 76.386,
    "temperature_c": 31.2, "feels_like_c": 35.0, "humidity_pct": 78,
    "wind_kmh": 9.4, "precipitation_mm": 0.0, "condition": "Partly cloudy",
    "observed_at": "2026-05-01T12:00",
}
WIKI = {
    "ok": True, "title": "Angamaly", "description": "Town in Kerala, India",
    "extract": ("Angamaly is a major town in Ernakulam district of Kerala, India. "
                "It lies along the eastern bank of the Periyar River and is known "
                "for its historic churches and as a major transport hub on NH 544."),
    "page_url": "https://en.wikipedia.org/wiki/Angamaly",
    "thumbnail": None,
}
NEARBY = {
    "tourist": {"ok": True, "category": "tourist", "count": 4, "items": [
        {"name": "Hill Palace Museum", "kind": "museum", "distance_km": 18.2},
        {"name": "Marine Drive Kochi", "kind": "attraction", "distance_km": 24.6},
        {"name": "Bolgatty Palace", "kind": "attraction", "distance_km": 22.1},
        {"name": "Kalady (birthplace of Adi Shankara)", "kind": "attraction", "distance_km": 8.4},
    ]},
    "railway": {"ok": True, "category": "railway", "count": 3, "items": [
        {"name": "Angamaly Railway Station", "kind": "station", "distance_km": 1.6},
        {"name": "Aluva Railway Station", "kind": "station", "distance_km": 11.4},
        {"name": "Ernakulam Town", "kind": "station", "distance_km": 28.0},
    ]},
    "metro": {"ok": True, "category": "metro", "count": 2, "items": [
        {"name": "Aluva Metro", "kind": "subway", "distance_km": 11.6},
        {"name": "Pulinchodu Metro", "kind": "subway", "distance_km": 13.2},
    ]},
    "bus": {"ok": True, "category": "bus", "count": 2, "items": [
        {"name": "Angamaly KSRTC Bus Stand", "kind": "bus_station", "distance_km": 1.2},
        {"name": "Aluva Bus Stand", "kind": "bus_station", "distance_km": 11.8},
    ]},
    "airport": {"ok": True, "category": "airport", "count": 1, "items": [
        {"name": "Cochin International Airport", "kind": "aerodrome", "distance_km": 11.9},
    ]},
}


def main() -> None:
    prefab_html, simple_html, spec = build_dashboard(
        pincode="683572", postal=POSTAL, weather=WEATHER, wiki=WIKI, nearby=NEARBY,
    )
    OUT_PREFAB.write_text(prefab_html, encoding="utf-8")
    OUT_SIMPLE.write_text(simple_html, encoding="utf-8")
    SPEC.write_text(spec, encoding="utf-8")
    print(f"Wrote {len(prefab_html):>10,} bytes -> {OUT_PREFAB.name}  (PRIMARY: Prefab UI)")
    print(f"Wrote {len(simple_html):>10,} bytes -> {OUT_SIMPLE.name}  (fallback: pure HTML)")
    print(f"Wrote {len(spec):>10,} bytes -> {SPEC.name}  (Prefab spec)")
    print()
    print("Open in your browser:")
    print(f"  Prefab UI       : file://{OUT_PREFAB}")
    print(f"  Static fallback : file://{OUT_SIMPLE}")
    print()
    # Sanity checks against the static fallback (deterministic markup)
    checks = [
        ("Pincode 683572", "683572" in simple_html),
        ("Area: Angamaly", "Angamaly" in simple_html),
        ("Weather: 31.2°C", "31.2" in simple_html),
        ("Wikipedia extract", "Periyar" in simple_html),
        ("Tourist: Hill Palace", "Hill Palace" in simple_html),
        ("Railway: Angamaly Railway", "Angamaly Railway" in simple_html),
        ("Metro: Aluva Metro", "Aluva Metro" in simple_html),
        ("Bus: KSRTC", "KSRTC" in simple_html),
        ("Airport: Cochin International", "Cochin International" in simple_html),
        ("Sources footer", "Sources" in simple_html),
        ("Prefab bundled (≥1MB)", len(prefab_html) > 1_000_000),
    ]
    print("Sanity checks:")
    for label, ok in checks:
        mark = "OK " if ok else "MISS"
        print(f"  [{mark}] {label}")


if __name__ == "__main__":
    main()
