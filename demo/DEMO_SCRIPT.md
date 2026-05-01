# YouTube Demo Script — Pincode Insights Agent

Total runtime target: **~5 minutes**. Speak naturally; these are talking
points, not a teleprompter.

## Pre-flight (do this off-camera)

* `pip install -r requirements.txt` already done.
* `.env` already populated with `OPENAI_API_KEY`.
* Two terminal windows split-screen, OR one terminal + one browser tab.
* Browser zoomed to 110% so the dashboard reads well on a 1080p recording.
* `reports/` is empty (delete leftovers).

## 0:00 — 0:30 · Hook

> "Today I'm going to show you an agent that, from a single prompt,
> looks up an Indian pincode, gathers data from three different APIs,
> writes a report to disk, and renders a dashboard in my browser. The
> whole thing is built on Anthropic's Model Context Protocol, runs on
> OpenAI's gpt-4o-mini, and the UI is rendered with Prefab — a brand-new
> Python framework for generative UIs."

Show the project tree (`tree -L 2 .` or the IDE side panel).

## 0:30 — 1:15 · Tour the code (fast)

1. Open `pincode_server.py` — point at the three sections:
   *internet tools* (8 of them: postal, weather, wiki, + 5 OSM nearby),
   *file CRUD with sandboxing*, *Prefab UI renderer*.
2. Highlight `_safe_path()` and call out path-traversal protection.
3. Open `agent.py` — point at the system prompt builder, the
   `FUNCTION_CALL` / `FINAL_ANSWER` parser, the `coerce_args()` helper
   that respects each tool's JSON schema, and the `_build_report_data`
   safety net that guarantees a dashboard always renders.
4. Open `prefab_dashboard.py` — show `build_prefab_html()` with its
   `with Card():` / `with Grid():` / `Metric()` / `Table()` / `Badge()`
   context-manager DSL. Emphasise: this is composing a real Prefab UI
   spec; the bundled React renderer turns it into the page you see.

Soundbite: "The agent never hallucinates argument types — every value
the LLM emits is coerced against the tool's actual schema before the
call goes out."

## 1:15 — 3:00 · Live run (pick ONE of these two paths)

### Path A — Polished demo using the web launcher (recommended)

```bash
python launcher.py
# open http://localhost:8000 in Chrome
```

Show **three back-to-back queries with the same pincode** so viewers can
see the LLM picking different tools each time:

**Query 1 — full sweep** (click "Everything" chip, then Search):
* Narrate as every step lights up green: "All 8 internet tools fire,
  save_report, then render. The LLM chose the full plan because the
  question is open-ended."
* Briefly open the **💭 thought banner** above the progress list:
  *"That's the LLM's reasoning — visible in real time."*

**Query 2 — narrow** (click "Just weather" chip, then Search):
* Watch ONLY postal lookup and weather light up green; the other six
  internet tools stay dashed/gray (skipped). Narrate:
  > "Same pincode, different question — and the LLM picked exactly two
  > tools. It read the question, looked at the catalog, decided weather
  > was all that was needed. This isn't a hardcoded plan; it's real
  > LLM-driven dispatch."

**Query 3 — compound** (click "Trains & buses" chip OR type
*"trains, buses, and a Wikipedia summary"*, then Search):
* Watch railway, bus, AND wiki all light up — the metro/airport/tourist
  tools stay skipped. The thought banner explicitly mentions the
  reasoning. Narrate:
  > "Compound query — the LLM parsed all three asks out of one sentence
  > and picked exactly the matching tools."

Then expand the **Live log** section once and point at the `[MCP →]` and
`[MCP ←]` JSON-RPC frames streaming through:
> "These are the actual MCP wire frames — JSON-RPC tools/call requests
> and responses going over stdio between the agent and the server. This
> is real Anthropic Model Context Protocol traffic, not just Python
> function calls."

When all steps are done and the "Open Prefab dashboard" button appears,
click it.

### Path B — Pure-terminal demo (more developer-flavoured)

```bash
python agent.py
```

Narrate the coloured trace as it scrolls:

* `[BOOT]` — agent launches the MCP server as a child process.
* `[TOOLS]` — discovers all 14 tools.
* `[ITER 1] [LLM] FUNCTION_CALL: lookup_pincode|683572` — the LLM
  picked the right tool unprompted.
* `[MCP →]` and `[MCP ←]` — the literal JSON-RPC frames going over the
  stdio MCP transport.
* `[CALL]` / `[RESULT]` — the agent-side view of each call.
* Repeat for the eight internet tools, save_report, then render.
* `Run summary` table at the end — green ticks per tool.
* `[DONE]` — read the FINAL_ANSWER aloud.

When the dashboard URL appears, **CMD-click it** in the terminal.

## 3:00 — 4:00 · Show the dashboard

* The hero card — pincode 683572, Angamaly, Ernakulam, Kerala.
* The KPI strip — post-office count, district, division, region.
* The post-office table — note the "Delivery / Non-Delivery" badges.
* The weather widget — current temp, feels-like, humidity, wind.
* The "Getting around & nearby" section — five small cards (tourist,
  railway, metro, bus, airport) with distances, populated from
  OpenStreetMap.
* The Wikipedia card — title, description, extract, source link.
* Footer — sources strip.

Soundbite: "Every component on the screen — Card, Grid, Metric, Table,
Badge — comes from Prefab UI's component library. I describe the layout
in Python with a context-manager DSL, Prefab compiles it to JSON, and
the bundled React renderer turns it into this page. No JavaScript
written by me; no CDN to fail; the whole page is one ~6 MB self-contained
HTML file."

Open the second URL too — the static fallback. Tell viewers: "If the
React renderer ever fails on a viewer's machine, this same dashboard
also exists as a pure HTML/CSS file with no JavaScript at all."

## 4:00 — 4:40 · The report file

Open `reports/pincode_683572_report.txt` in the IDE.

> "This is the report the agent wrote to disk. Notice it includes
> structured data from all three internet sources — and because every
> file tool is sandboxed to `reports/`, an adversarial prompt can't
> trick the agent into writing to `/etc/passwd` or escaping the folder."

Run a quick demo:

```bash
ls reports/
```

## 4:40 — 5:00 · Wrap

> "That's the whole loop: one user prompt → 5 tool calls across 3
> different tool categories → a saved report and a live dashboard. The
> code is small enough to read in one sitting; check the README for the
> architecture diagram and the link to the repo."

End on the dashboard.

## Backup plan if the API rate-limits mid-demo

Mention it explicitly — "the agent retries failed LLM calls and the
ReAct loop self-corrects on parse errors" — then re-run. The
`LLM_SLEEP_SECS = 2` keeps each call comfortably under tier-1 limits.
