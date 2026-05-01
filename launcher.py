"""Web launcher for the Pincode Insights agent.

Tiny Flask app that gives non-technical users a friendly UI:

    python launcher.py
    # then open http://localhost:8000

The launcher spawns `python agent.py <pincode>` as a subprocess, parses
its stdout into status events, and streams them to the browser via
Server-Sent Events. When the agent finishes, an "Open dashboard" button
appears that points at the rendered Prefab UI.

No new tooling beyond Flask. The CLI (`python agent.py`) still works
standalone — this is just a wrapper.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from flask import Flask, Response, request

PROJECT_ROOT = Path(__file__).resolve().parent
AGENT = PROJECT_ROOT / "agent.py"
PORT = int(os.environ.get("LAUNCHER_PORT", "8000"))

# Tool name -> friendly label shown in the progress UI.
TOOL_LABELS: dict[str, str] = {
    "lookup_pincode":          "Postal lookup (postalpincode.in)",
    "get_area_weather":        "Local weather (Open-Meteo)",
    "get_wikipedia_summary":   "Wikipedia summary",
    "get_tourist_attractions": "Tourist attractions (OpenStreetMap)",
    "get_railway_stations":    "Railway stations",
    "get_metro_stations":      "Metro stations",
    "get_bus_stations":        "Bus stations",
    "get_airports":            "Airports",
    "save_report":             "Save report to disk",
    "render_pincode_dashboard": "Render Prefab dashboard",
}

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
CALL_RE = re.compile(r"\[CALL\]\s+(\w+)\(")
TOOL_ERR_RE = re.compile(r"\[TOOL-ERROR\]\s+(\w+):")
THOUGHT_RE = re.compile(r"\[THOUGHT\]\s+(.+)$")
URL_RE = re.compile(r"http://127\.0\.0\.1:\d+/dashboard_\w+\.html")

app = Flask(__name__)


# ─────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────
@app.route("/")
def index() -> str:
    return INDEX_HTML.replace("__TOOL_JSON__", json.dumps(TOOL_LABELS))


@app.route("/run/<pincode>")
def run(pincode: str) -> Response:
    """Spawn the agent and stream its output as SSE events.

    Query params:
        q  — the user's free-text question (optional; default = full sweep)
    """
    if not re.fullmatch(r"\d{6}", pincode):
        return Response(
            f"data: {json.dumps({'type': 'error', 'msg': 'Pincode must be 6 digits'})}\n\n",
            mimetype="text/event-stream",
        )
    query = request.args.get("q", "").strip()
    return Response(_stream_agent(pincode, query), mimetype="text/event-stream")


def _stream_agent(pincode: str, query: str):
    """Yield Server-Sent Events parsed from `python agent.py <pincode> <query>` stdout."""
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "NO_COLOR": "1"}
    args = [sys.executable, "-u", str(AGENT), pincode]
    if query:
        args.append(query)
    proc = subprocess.Popen(
        args,
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        text=True,
        bufsize=1,
    )
    yield _sse({"type": "boot", "pincode": pincode, "query": query})

    last_tool: str | None = None
    dashboard_url: str | None = None
    static_url: str | None = None

    try:
        for raw in iter(proc.stdout.readline, ""):
            line = ANSI_RE.sub("", raw).rstrip()
            if not line:
                continue
            yield _sse({"type": "log", "line": line})

            # LLM reasoning (THOUGHT line) — surfaced as a live banner
            m = THOUGHT_RE.search(line)
            if m:
                yield _sse({"type": "thought", "text": m.group(1).strip()})
                continue

            # tool start
            m = CALL_RE.search(line)
            if m:
                last_tool = m.group(1)
                yield _sse({
                    "type": "tool_start",
                    "tool": last_tool,
                    "label": TOOL_LABELS.get(last_tool, last_tool),
                })
                continue

            # tool success
            if "[RESULT]" in line and last_tool:
                yield _sse({"type": "tool_end", "tool": last_tool, "ok": True})
                last_tool = None
                continue

            # tool failure
            m = TOOL_ERR_RE.search(line)
            if m:
                yield _sse({"type": "tool_end", "tool": m.group(1), "ok": False})
                last_tool = None
                continue

            # safety net firing
            if "[SAFETY-NET]" in line:
                yield _sse({"type": "safety_net"})
                continue

            # capture dashboard URLs
            for url in URL_RE.findall(line):
                if "_simple.html" in url and not static_url:
                    static_url = url
                elif "_simple.html" not in url and not dashboard_url:
                    dashboard_url = url
    finally:
        proc.wait(timeout=5)

    yield _sse({
        "type": "done",
        "exit_code": proc.returncode,
        "dashboard_url": dashboard_url,
        "static_url": static_url,
    })


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


# ─────────────────────────────────────────────────────────────────────────
# Inline HTML (no template files — single-file launcher)
# ─────────────────────────────────────────────────────────────────────────
INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pincode Insights</title>
<style>
  *, *::before, *::after { box-sizing: border-box; }
  :root {
    --bg: #f6f7fb; --surface: #fff; --ink: #0f172a; --muted: #64748b;
    --line: #e2e8f0; --indigo: #4f46e5; --purple: #7c3aed;
    --green: #16a34a; --red: #dc2626; --amber: #d97706;
  }
  body {
    margin: 0; font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg); color: var(--ink);
  }
  main { max-width: 760px; margin: 0 auto; padding: 48px 24px; }
  .hero { background: linear-gradient(135deg, var(--indigo), var(--purple));
    color: #fff; padding: 32px 28px; border-radius: 16px;
    box-shadow: 0 12px 30px rgba(79,70,229,.25); margin-bottom: 28px; }
  .hero h1 { margin: 0 0 6px; font-size: 28px; font-weight: 700; }
  .hero p { margin: 0; opacity: .85; font-size: 15px; }
  form { display: grid; gap: 12px; margin: 24px 0; }
  .row { display: flex; gap: 12px; }
  input[type=text], textarea {
    flex: 1; padding: 14px 16px; font-size: 16px; border: 1px solid var(--line);
    border-radius: 12px; background: var(--surface); outline: none;
    font-family: inherit; resize: vertical;
  }
  input[type=text] { letter-spacing: .04em; font-variant-numeric: tabular-nums; font-size: 18px; }
  textarea { min-height: 70px; line-height: 1.5; }
  input[type=text]:focus, textarea:focus {
    border-color: var(--indigo); box-shadow: 0 0 0 3px rgba(79,70,229,.15);
  }
  .label { font-size: 12px; font-weight: 600; color: var(--muted);
    text-transform: uppercase; letter-spacing: .06em; margin: 0 0 -4px; }
  .chips { display: flex; gap: 6px; flex-wrap: wrap; margin-top: -4px; }
  .chip { padding: 5px 12px; background: #eef2ff; color: #4338ca;
    border: 0; border-radius: 999px; font-size: 12px; font-weight: 500;
    cursor: pointer; transition: background .15s; }
  .chip:hover { background: #e0e7ff; }
  button {
    padding: 14px 24px; font-size: 16px; font-weight: 600; cursor: pointer;
    border: 0; border-radius: 12px; color: #fff; background: var(--indigo);
    transition: transform .05s, background .15s;
  }
  button:hover { background: #4338ca; }
  button:active { transform: scale(.98); }
  button:disabled { background: #94a3b8; cursor: not-allowed; }
  .card {
    background: var(--surface); border: 1px solid var(--line); border-radius: 14px;
    padding: 20px 24px; margin: 20px 0; box-shadow: 0 4px 12px rgba(15,23,42,.04);
  }
  .card h2 { margin: 0 0 14px; font-size: 16px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
  .thought-banner {
    background: linear-gradient(90deg, #eef2ff, #f5f3ff);
    border: 1px solid #c7d2fe; border-radius: 12px; padding: 12px 16px;
    margin-bottom: 16px; font-style: italic; color: #4338ca;
    display: flex; gap: 10px; align-items: flex-start; transition: opacity .2s;
  }
  .thought-banner .bulb { font-style: normal; flex-shrink: 0; }
  .thought-banner .text { flex: 1; }
  ul.steps { list-style: none; padding: 0; margin: 0; display: grid; gap: 8px; }
  ul.steps li { display: flex; align-items: center; gap: 12px; padding: 8px 12px;
    border-radius: 8px; font-size: 15px; transition: background .15s; }
  ul.steps li.running { background: #eef2ff; color: var(--indigo); font-weight: 500; }
  ul.steps li.done    { background: #f0fdf4; color: var(--green); }
  ul.steps li.failed  { background: #fef2f2; color: var(--red); }
  ul.steps li.pending { color: var(--muted); }
  .icon { display: inline-flex; width: 22px; height: 22px;
    align-items: center; justify-content: center; font-weight: 700; }
  .icon.spin { animation: spin 1.2s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  details { margin-top: 16px; }
  summary { cursor: pointer; font-size: 13px; color: var(--muted);
    user-select: none; padding: 6px 0; }
  pre { background: #0f172a; color: #e2e8f0; padding: 14px 16px; border-radius: 10px;
    font-size: 12px; line-height: 1.5; max-height: 360px; overflow: auto;
    white-space: pre-wrap; word-break: break-word; }
  .actions { display: flex; gap: 12px; flex-wrap: wrap; }
  a.dash {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 12px 18px; background: var(--green); color: #fff;
    text-decoration: none; border-radius: 12px; font-weight: 600; font-size: 15px;
  }
  a.dash:hover { background: #15803d; }
  a.dash.secondary { background: var(--surface); color: var(--ink);
    border: 1px solid var(--line); }
  a.dash.secondary:hover { background: var(--bg); }
  .hidden { display: none !important; }
  .footer { color: var(--muted); font-size: 13px; text-align: center; margin-top: 36px; }
</style>
</head>
<body>
<main>
  <div class="hero">
    <h1>Pincode Insights</h1>
    <p>Type any 6-digit Indian pincode. Watch a multi-tool MCP agent gather
       postal, weather, Wikipedia and OpenStreetMap data live, then render a
       Prefab UI dashboard.</p>
  </div>

  <form id="form" autocomplete="off">
    <p class="label">Pincode</p>
    <div class="row">
      <input id="pincode" type="text" inputmode="numeric" maxlength="6"
             placeholder="e.g. 683572" required pattern="\\d{6}" value="683572">
    </div>
    <p class="label">What do you want to know?</p>
    <textarea id="query" rows="2" placeholder="e.g. just the weather, or trains and tourist spots, or everything"></textarea>
    <div class="chips" id="chips"></div>
    <div class="row">
      <button id="run-btn" type="submit" style="flex:1">Search</button>
    </div>
  </form>

  <div id="thought-banner" class="thought-banner hidden">
    <span class="bulb">💭</span><span class="text" id="thought-text"></span>
  </div>

  <section id="progress" class="card hidden">
    <h2>Progress</h2>
    <ul id="steps" class="steps"></ul>
  </section>

  <section id="actions" class="card hidden">
    <h2>Done</h2>
    <div class="actions">
      <a id="open-prefab" class="dash" href="#" target="_blank">Open Prefab dashboard →</a>
      <a id="open-static" class="dash secondary" href="#" target="_blank">Static fallback</a>
    </div>
  </section>

  <details id="log-block" class="hidden">
    <summary>Live log (every MCP frame, every iteration)</summary>
    <pre id="log"></pre>
  </details>

  <p class="footer">MCP agent · OpenAI gpt-4o-mini · Prefab UI · Open data: postalpincode.in, Open-Meteo, Wikipedia, OpenStreetMap</p>
</main>

<script>
  const TOOLS = __TOOL_JSON__;
  const TOOL_ORDER = Object.keys(TOOLS);

  const QUICK_PICKS = [
    ["Everything", ""],
    ["Just weather", "Just the local weather, nothing else."],
    ["Trains & buses", "Just the nearby railway and bus stations."],
    ["Tourist spots", "Just the nearby tourist attractions and a Wikipedia summary."],
    ["Postal only", "Only the postal office details — no weather, wiki, or nearby."],
    ["Weather + airport", "Local weather and the nearest airport."],
  ];

  const $ = (id) => document.getElementById(id);
  const form = $("form"), pin = $("pincode"), q = $("query"), btn = $("run-btn");
  const chipsEl = $("chips");
  const progress = $("progress"), stepsEl = $("steps");
  const actions = $("actions"), prefabA = $("open-prefab"), staticA = $("open-static");
  const logBlock = $("log-block"), logEl = $("log");
  const thoughtBanner = $("thought-banner"), thoughtText = $("thought-text");

  // Render quick-pick chips
  QUICK_PICKS.forEach(([label, queryText]) => {
    const chip = document.createElement("button");
    chip.type = "button"; chip.className = "chip"; chip.textContent = label;
    chip.addEventListener("click", () => { q.value = queryText; q.focus(); });
    chipsEl.appendChild(chip);
  });

  function resetSteps() {
    stepsEl.innerHTML = "";
    TOOL_ORDER.forEach((tool) => {
      const li = document.createElement("li");
      li.id = "step-" + tool;
      li.className = "pending";
      li.innerHTML = `<span class="icon">·</span><span>${TOOLS[tool]}</span>`;
      stepsEl.appendChild(li);
    });
  }
  function setStep(tool, state) {
    const li = document.getElementById("step-" + tool);
    if (!li) return;
    li.className = state;
    const icon = li.querySelector(".icon");
    icon.className = "icon" + (state === "running" ? " spin" : "");
    icon.textContent =
      state === "running" ? "⟳" :
      state === "done"    ? "✓" :
      state === "failed"  ? "✗" : "·";
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const v = pin.value.trim();
    const queryStr = q.value.trim();
    if (!/^\\d{6}$/.test(v)) { alert("Please enter a 6-digit pincode."); return; }

    btn.disabled = true; btn.textContent = "Running…";
    resetSteps();
    progress.classList.remove("hidden");
    actions.classList.add("hidden");
    logBlock.classList.remove("hidden");
    logEl.textContent = "";
    thoughtBanner.classList.add("hidden");
    thoughtText.textContent = "";

    const url = `/run/${encodeURIComponent(v)}` + (queryStr ? `?q=${encodeURIComponent(queryStr)}` : "");
    const es = new EventSource(url);
    es.onmessage = (ev) => {
      const data = JSON.parse(ev.data);
      if (data.type === "log") {
        logEl.textContent += data.line + "\\n";
        logEl.scrollTop = logEl.scrollHeight;
      } else if (data.type === "thought") {
        thoughtBanner.classList.remove("hidden");
        thoughtText.textContent = data.text;
      } else if (data.type === "tool_start") {
        setStep(data.tool, "running");
      } else if (data.type === "tool_end") {
        setStep(data.tool, data.ok ? "done" : "failed");
      } else if (data.type === "safety_net") {
        setStep("render_pincode_dashboard", "running");
      } else if (data.type === "done") {
        es.close();
        btn.disabled = false; btn.textContent = "Search";
        document.querySelectorAll("ul.steps li.pending .icon").forEach((i) => {
          i.textContent = "−"; i.parentElement.style.opacity = ".5";
        });
        if (data.dashboard_url) {
          prefabA.href = data.dashboard_url;
          staticA.href = data.static_url || data.dashboard_url;
          if (!data.static_url) staticA.classList.add("hidden");
          actions.classList.remove("hidden");
        } else {
          alert("The agent ran but didn't produce a dashboard URL. See the log below.");
        }
      } else if (data.type === "error") {
        alert(data.msg);
        es.close(); btn.disabled = false; btn.textContent = "Search";
      }
    };
    es.onerror = () => { es.close(); btn.disabled = false; btn.textContent = "Search"; };
  });
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(f"\n  \033[1;35mPincode Insights launcher\033[0m  →  http://localhost:{PORT}\n")
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
