# Indian Pincode Insights Explorer

An end-to-end **MCP (Model Context Protocol)** agentic project: a single-prompt
agent that takes an Indian 6-digit pincode, gathers postal/weather/Wikipedia
data from the open internet, persists a structured report to disk, and
renders a rich **Prefab UI** dashboard in your browser.

> Default test pincode: **683572** — Angamaly, Kerala.

```
                  ┌────────────────────────┐
USER prompt ───▶  │ agent.py (gpt-4o-mini) │ ──▶ FUNCTION_CALL ──▶ MCP stdio ─┐
                  └────────────────────────┘                                  │
                          ▲                                                 ▼
                          │                                       ┌──────────────────┐
                          └────────  TOOL result  ◀────────────────│ pincode_server.py│
                                                                   │  (FastMCP)       │
                                                                  └─┬───────┬────────┘
                                                                    │       │
                                            ┌───────────────────────┘       └──────────────┐
                                  internet tools                            file CRUD + Prefab UI
                  postalpincode.in · open-meteo · wikipedia                 reports/ + prefab_ui/
```

## Project layout

```
eag_assmt_mcp/
├── .env.example         # template — copy to .env and fill OPENAI_API_KEY
├── .gitignore
├── README.md
├── requirements.txt
├── pincode_server.py    # FastMCP server, all 9 tools
├── prefab_dashboard.py  # Pure rendering: builds the dashboard component tree
├── agent.py             # ReAct agent loop (OpenAI gpt-4o-mini over stdio)
├── reports/             # CRUD output (created at runtime)
└── prefab_ui/           # Generated dashboard HTML (served on http://127.0.0.1:7777)
```

## Tool catalog (14 tools, 3 categories)

| Category    | Tool                        | Purpose                                       |
| ----------- | --------------------------- | --------------------------------------------- |
| Internet    | `lookup_pincode`            | Postal info from postalpincode.in (no auth)   |
| Internet    | `get_area_weather`          | Current weather via Open-Meteo (no auth)      |
| Internet    | `get_wikipedia_summary`     | Wikipedia REST summary (no auth)              |
| Internet    | `get_tourist_attractions`   | Nearby tourist POIs from OpenStreetMap        |
| Internet    | `get_railway_stations`      | Nearby railway stations (OSM)                 |
| Internet    | `get_metro_stations`        | Nearby metro / subway stations (OSM)          |
| Internet    | `get_bus_stations`          | Nearby bus stations / terminals (OSM)         |
| Internet    | `get_airports`              | Nearby airports / aerodromes (OSM)            |
| File CRUD   | `save_report`               | Create or overwrite a file in `reports/`      |
| File CRUD   | `read_report`               | Read a file from `reports/`                   |
| File CRUD   | `append_to_report`          | Append to a file in `reports/`                |
| File CRUD   | `list_reports`              | List files in `reports/`                      |
| File CRUD   | `delete_report`             | Delete a file from `reports/`                 |
| Prefab UI   | `render_pincode_dashboard`  | Build a Prefab UI dashboard (bundled React renderer) and serve it |

All file tools are **sandboxed** — paths are `resolve()`-d and rejected if
they escape `reports/`. No traversal, no dotfiles, no nested paths.

## How to run

Prereqs: Python 3.10+, an active virtualenv, and an OpenAI API key
([platform.openai.com/api-keys](https://platform.openai.com/api-keys)).

```bash
# 1. Install
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# then edit .env and paste your OPENAI_API_KEY
# (optionally set OPENAI_MODEL — defaults to gpt-4o-mini)

# 3. (Optional) Smoke-test the MCP server alone
mcp dev pincode_server.py

# 4a. Friendly web UI for non-technical users  (RECOMMENDED for demos)
python launcher.py
# then open http://localhost:8000

# 4b. Or stay in the terminal
python agent.py              # interactive prompt
python agent.py 110001       # CLI arg
```

### Two ways to use it

| Surface           | Best for                                     | Command            |
| ----------------- | -------------------------------------------- | ------------------ |
| **Web launcher**  | Non-technical users, polished YouTube demo   | `python launcher.py` |
| **CLI agent**     | Developers, debugging, headless servers      | `python agent.py`  |

The web launcher (Flask, ~80 lines) gives you a single-page app: type a
pincode, watch each MCP tool light up green/red live as the agent works,
then click "Open Prefab dashboard". Everything runs locally — the
launcher just spawns `agent.py` as a subprocess and streams its output.

When the agent finishes you'll see:

* a coloured trace of every `FUNCTION_CALL` and tool result,
* a Run summary showing `✓ / · / ✗` for every tool,
* a new file under `reports/` (e.g. `pincode_683572_report.txt`),
* three URLs / files in `prefab_ui/`:
    - `dashboard_<pin>.html` — **Prefab UI** rendered via the bundled React
      renderer (~6 MB, fully self-contained, no CDN, opens anywhere)
    - `dashboard_<pin>_simple.html` — pure-HTML fallback that always renders
    - `dashboard_<pin>.json` — the underlying Prefab declarative spec.

> The HTTP server lives inside the MCP server process. Keep `agent.py`
> running — or just open the saved `prefab_ui/dashboard_<pin>.html` file
> directly in your browser; it's fully self-contained.

## Architecture (one paragraph)

`agent.py` boots `pincode_server.py` as a child process over MCP stdio,
calls `list_tools()`, and injects the live tool catalog into a tight ReAct
system prompt sent to OpenAI's `gpt-4o-mini`. Each turn the LLM emits
exactly one line — either `FUNCTION_CALL: tool|arg1|arg2` or
`FINAL_ANSWER: …`. The agent parses the line, coerces arguments using
the tool's JSON schema, invokes the tool through
`ClientSession.call_tool`, and feeds the result back. After the loop, a
**safety net** auto-invokes `render_pincode_dashboard` with whatever data
was collected if the LLM never got there itself, so the dashboard is
guaranteed to render. The server side is a `FastMCP` instance with three
tool families: HTTP calls to public open-data endpoints (postalpincode,
Open-Meteo, Wikipedia, OpenStreetMap Overpass), sandboxed CRUD over
`reports/`, and a Prefab UI renderer that uses prefab-ui's Python DSL to
compose Cards, Metrics, Tables, Badges and a Grid, then bakes the whole
thing into a self-contained HTML page via Prefab's bundled React
renderer (no CDN dependency).

## Screenshot

<img width="1268" height="679" alt="image" src="https://github.com/user-attachments/assets/acdb4ba5-8158-4604-98aa-51b4d7e19eaa" />


## Troubleshooting

* **`OPENAI_API_KEY is not set`** — copy `.env.example` to `.env` and fill it in.
* **Port 7777 in use** — set `DASHBOARD_PORT=8080` (or any free port) in `.env`.
* **Network errors** — the public APIs we use (postalpincode.in,
  open-meteo.com, en.wikipedia.org) require outbound HTTPS; check your firewall.
* **Browser shows blank dashboard** — your network may block jsDelivr.
  Open the generated `prefab_ui/dashboard_<pin>.html` directly; if it's
  still blank, try a different network or VPN.
