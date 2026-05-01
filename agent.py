"""Indian Pincode Insights — OpenAI-powered agent.

Connects to `pincode_server.py` over STDIO via the official MCP SDK,
injects tool descriptions into a system prompt, and runs a ReAct-style
loop in two response formats:

    FUNCTION_CALL: tool_name|arg1|arg2|...
    FINAL_ANSWER:  <free-form text>

Args are coerced based on each tool's JSON schema. Every tool call and
every LLM call is wrapped in try/except. Verbose logs make every step
visible during a demo recording.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import webbrowser
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI

# ─────────────────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
SERVER_PATH = PROJECT_ROOT / "pincode_server.py"
MAX_ITERATIONS = 14  # postal + weather + wiki + 5 nearby + save + render + final + slack
LLM_SLEEP_SECS = 2.0
MODEL_NAME = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
# Print JSON-RPC-style MCP frames around each tool call (set MCP_FRAMES=0 to silence).
LOG_MCP_FRAMES = os.environ.get("MCP_FRAMES", "1") != "0"

DEFAULT_PINCODE = "683572"  # Angamaly, Kerala
DEFAULT_QUERY = (
    "Tell me everything you can — postal info, weather, Wikipedia summary, "
    "and what's nearby (tourist spots, trains, metro, buses, airports)."
)


def build_prompt(pincode: str, query: str) -> str:
    """The natural-language prompt — pincode + the user's free-text question."""
    q = (query or DEFAULT_QUERY).strip()
    return (
        f"Indian pincode: {pincode}\n"
        f"User's question: {q}\n\n"
        f"Pick the minimum set of MCP tools that answer the question, gather the data, "
        f"save a text report to 'pincode_{pincode}_report.txt', and render a dashboard."
    )


def ask_for_pincode(cli_arg: str | None) -> str:
    """Resolve the pincode: CLI arg > interactive prompt > default."""
    if cli_arg:
        candidate = cli_arg.strip()
    else:
        try:
            entered = input(
                f"\033[1mEnter Indian pincode\033[0m "
                f"(6 digits, press Enter for default {DEFAULT_PINCODE}): "
            ).strip()
        except EOFError:
            entered = ""
        candidate = entered or DEFAULT_PINCODE
    if not re.fullmatch(r"\d{6}", candidate):
        raise SystemExit(f"\033[31mInvalid pincode {candidate!r} — must be 6 digits.\033[0m")
    return candidate


def ask_for_query(cli_arg: str | None) -> str:
    """Resolve the user's free-text query: CLI arg > interactive prompt > default."""
    if cli_arg is not None:
        return cli_arg.strip() or DEFAULT_QUERY
    try:
        print(f"\033[1mWhat do you want to know?\033[0m  (compound questions are fine)")
        print(f"  e.g. \"just the weather\"")
        print(f"       \"trains and buses near here\"")
        print(f"       \"tourist spots plus a Wikipedia summary\"")
        entered = input("Query (Enter for default — everything): ").strip()
    except EOFError:
        entered = ""
    return entered or DEFAULT_QUERY


# ─────────────────────────────────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────────────────────────────────
def log(label: str, body: str = "", *, color: str = "36") -> None:
    """Print a labelled log line with ANSI colour for demo readability."""
    head = f"\033[{color};1m[{label}]\033[0m"
    if body:
        print(f"{head} {body}", flush=True)
    else:
        print(head, flush=True)


def preview(value: Any, limit: int = 280) -> str:
    """Truncate large values for log output."""
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + " …"


def log_mcp_request(tool_name: str, kwargs: dict, request_id: int) -> None:
    """Log the outgoing JSON-RPC frame the MCP SDK is about to send."""
    if not LOG_MCP_FRAMES:
        return
    frame = {
        "jsonrpc": "2.0", "id": request_id,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": kwargs},
    }
    text = json.dumps(frame, ensure_ascii=False, default=str)
    if len(text) > 220:
        text = text[:220] + " …}"
    log("MCP →", text, color="90")  # gray


def log_mcp_response(request_id: int, *, ok: bool, content_preview: str) -> None:
    """Log the incoming JSON-RPC frame the MCP SDK just received."""
    if not LOG_MCP_FRAMES:
        return
    if ok:
        frame = {
            "jsonrpc": "2.0", "id": request_id,
            "result": {"content": [{"type": "text", "text": content_preview[:120]}]},
        }
    else:
        frame = {
            "jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32000, "message": content_preview[:120]},
        }
    text = json.dumps(frame, ensure_ascii=False, default=str)
    if len(text) > 220:
        text = text[:220] + " …}"
    log("MCP ←", text, color="90")


# ─────────────────────────────────────────────────────────────────────────
# Prompt assembly
# ─────────────────────────────────────────────────────────────────────────
def render_tool_card(tool: Any) -> str:
    """One-line description of an MCP tool for the system prompt."""
    schema = tool.inputSchema or {}
    props = (schema.get("properties") or {})
    required = set(schema.get("required") or [])
    parts = []
    for name, spec in props.items():
        kind = spec.get("type", "any")
        marker = "" if name in required else "?"
        parts.append(f"{name}{marker}:{kind}")
    sig = ", ".join(parts)
    desc = (tool.description or "").strip().splitlines()[0]
    return f"- {tool.name}({sig}) — {desc}"


def build_system_prompt(tools: list[Any]) -> str:
    """Build the ReAct system prompt with the live tool catalog injected.

    The plan is intentionally NOT prescribed — the LLM must read the user's
    question and decide which tools to call. THOUGHT lines make the
    reasoning visible to the user.
    """
    catalog = "\n".join(render_tool_card(t) for t in tools)
    return f"""You are an autonomous agent that helps a user explore Indian pincodes.

The user gives you a 6-digit pincode and a free-text question (which may
be a single ask, a list of asks, or a compound sentence). Your job is to:

  (1) Reason briefly about which tools serve the user's question.
  (2) Call the MINIMUM set of MCP tools needed to answer it.
  (3) Save a text report to 'pincode_<pin>_report.txt'.
  (4) Render the dashboard with whatever data you collected.
  (5) Issue FINAL_ANSWER with the dashboard URL.

Each turn, emit ONE OR MORE lines, ending with EXACTLY ONE action line:

    THOUGHT: <one short sentence explaining why you're picking the next tool>
    FUNCTION_CALL: tool_name|arg1|arg2|...

Or to finish:

    THOUGHT: <one short sentence saying you're done>
    FINAL_ANSWER: <summary + dashboard URL>

THOUGHT lines are optional but encouraged — they let the user see your
reasoning. The action line is required.

Argument rules:
- Pass arguments positionally in the order they appear in the tool signature.
- For dict arguments (like report_data) pass a single JSON string as the value.
- Never include argument names — only values, separated by '|'.
- No markdown, no code fences.

Tool catalog:
{catalog}

Planning rules:
- Most internet tools other than lookup_pincode internally need the area name
  from the pincode lookup. lookup_pincode is cached, so it's safe to call
  once early even if the user only asks for, say, weather.
- Skip tools the user did NOT ask for. If they say "just the weather", do
  NOT call get_wikipedia_summary, the five nearby tools, etc.
- "Everything" or empty/general questions = call all eight internet tools.
- Always call save_report at least once before render_pincode_dashboard.
- ALWAYS call render_pincode_dashboard at the end, even if some tools were
  skipped — the renderer hides empty sections gracefully.

For render_pincode_dashboard, the argument MUST be a single JSON string
with this shape (omit keys for tools you didn't call OR pass an empty
dict for them — both work):

    {{"pincode": "<6-digit-pincode>",
      "postal":  <lookup_pincode result OR {{}}>,
      "weather": <get_area_weather result OR {{}}>,
      "wiki":    <get_wikipedia_summary result OR {{}}>,
      "nearby":  {{"tourist": <result OR {{}}>, "railway": <result OR {{}}>,
                  "metro": <result OR {{}}>, "bus": <result OR {{}}>,
                  "airport": <result OR {{}}>}}}}

The keys MUST be literally "postal", "weather", "wiki", "nearby" and the
five nearby keys MUST be "tourist", "railway", "metro", "bus", "airport".

Stop and emit FINAL_ANSWER as soon as the dashboard URL has been produced."""


# ─────────────────────────────────────────────────────────────────────────
# Argument coercion
# ─────────────────────────────────────────────────────────────────────────
def coerce_args(tool: Any, raw_args: list[str]) -> dict[str, Any]:
    """Map positional string args from the LLM to the tool's typed schema."""
    schema = tool.inputSchema or {}
    props = list((schema.get("properties") or {}).items())
    if len(raw_args) > len(props):
        raise ValueError(f"{tool.name} takes {len(props)} args, got {len(raw_args)}")

    coerced: dict[str, Any] = {}
    for (name, spec), value in zip(props, raw_args):
        kind = spec.get("type", "string")
        try:
            if kind == "integer":
                coerced[name] = int(value)
            elif kind == "number":
                coerced[name] = float(value)
            elif kind == "boolean":
                coerced[name] = str(value).strip().lower() in {"true", "1", "yes"}
            elif kind in {"object", "array"}:
                coerced[name] = json.loads(value)
            else:
                coerced[name] = str(value)
        except (ValueError, json.JSONDecodeError) as exc:
            raise ValueError(f"could not coerce arg {name}={value!r} to {kind}: {exc}") from exc
    return coerced


# ─────────────────────────────────────────────────────────────────────────
# LLM
# ─────────────────────────────────────────────────────────────────────────
def call_llm(client: OpenAI, system_prompt: str, history: list[str]) -> str:
    """Single OpenAI chat completion. Sleeps beforehand to be polite to rate limits.

    Returns the full multi-line response so the caller can parse THOUGHT
    lines alongside the action line.
    """
    time.sleep(LLM_SLEEP_SECS)
    user_block = "--- conversation so far ---\n" + "\n".join(history) + \
        "\n\nRespond with optional THOUGHT lines followed by ONE FUNCTION_CALL " \
        "or FINAL_ANSWER line:"
    resp = client.chat.completions.create(
        model=MODEL_NAME,
        temperature=0,
        max_tokens=600,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_block},
        ],
    )
    return (resp.choices[0].message.content or "").strip()


# ─────────────────────────────────────────────────────────────────────────
# Output parsing
# ─────────────────────────────────────────────────────────────────────────
def parse_llm_output(text: str) -> tuple[list[str], tuple[str, Any]]:
    """Parse a multi-line LLM response into (thoughts, action).

    Action is one of:
        ('call',  (name, args))
        ('final', summary_text)
        ('error', reason)

    Recognised line prefixes (case-insensitive): THOUGHT:, FUNCTION_CALL:,
    FINAL_ANSWER:. Code fences are stripped. Other prose is ignored.
    """
    raw_lines = [l.strip() for l in text.strip().splitlines()]
    # Strip ``` fences if any
    lines = [l for l in raw_lines if l and not l.startswith("```")]

    thoughts: list[str] = []
    action: tuple[str, Any] | None = None

    for line in lines:
        upper = line.upper()
        if upper.startswith("THOUGHT:"):
            thoughts.append(line.split(":", 1)[1].strip())
        elif upper.startswith("FUNCTION_CALL:"):
            body = line.split(":", 1)[1].strip()
            parts = body.split("|") if body else [""]
            name = parts[0].strip()
            args = [a.strip() for a in parts[1:]]
            while args and args[-1] == "":
                args.pop()
            if not name:
                action = ("error", "FUNCTION_CALL had no tool name")
            else:
                action = ("call", (name, args))
        elif upper.startswith("FINAL_ANSWER:"):
            action = ("final", line.split(":", 1)[1].strip())

    if action is None:
        return thoughts, ("error",
                          f"no FUNCTION_CALL or FINAL_ANSWER found in: {text[:200]!r}")
    return thoughts, action


# ─────────────────────────────────────────────────────────────────────────
# Main loop
# ─────────────────────────────────────────────────────────────────────────
async def run(prompt: str, pincode: str) -> None:
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env")
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY is not set. Copy .env.example to .env and fill it in.")

    client = OpenAI(api_key=api_key)
    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER_PATH)],
        env=os.environ.copy(),
    )

    log("BOOT", f"Launching MCP server: {SERVER_PATH.name}", color="35")
    async with AsyncExitStack() as stack:
        read, write = await stack.enter_async_context(stdio_client(server_params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()

        tools = (await session.list_tools()).tools
        by_name = {t.name: t for t in tools}
        log("TOOLS", f"discovered {len(tools)}: {', '.join(by_name)}", color="35")

        system_prompt = build_system_prompt(tools)
        history: list[str] = [f"USER: {prompt}"]
        dashboard_url: str | None = None
        # Capture each tool's parsed output so we can auto-render at the end
        # if the LLM somehow forgets / runs out of iterations.
        tool_results: dict[str, Any] = {}
        rendered = False

        for step in range(1, MAX_ITERATIONS + 1):
            log(f"ITER {step}", f"calling {MODEL_NAME} …", color="33")
            try:
                raw = call_llm(client, system_prompt, history)
            except Exception as exc:
                log("LLM-ERROR", str(exc), color="31")
                history.append(f"SYSTEM: LLM call failed ({exc}); retry with another action.")
                continue

            log("LLM", raw.replace("\n", " ⏎ "), color="36")
            thoughts, (kind, payload) = parse_llm_output(raw)

            for t in thoughts:
                log("THOUGHT", t, color="36")
                history.append(f"AGENT: THOUGHT: {t}")

            if kind == "final":
                log("DONE", payload, color="32")
                history.append(f"AGENT: FINAL_ANSWER: {payload}")
                break
            if kind == "error":
                log("PARSE-ERROR", payload, color="31")
                history.append(f"SYSTEM: {payload}. Reply with one valid FUNCTION_CALL or FINAL_ANSWER line.")
                continue

            name, raw_args = payload
            tool = by_name.get(name)
            if tool is None:
                log("PARSE-ERROR", f"unknown tool {name!r}", color="31")
                history.append(f"SYSTEM: tool {name!r} does not exist. Pick from {list(by_name)}.")
                continue

            try:
                kwargs = coerce_args(tool, raw_args)
            except ValueError as exc:
                log("ARG-ERROR", str(exc), color="31")
                history.append(f"SYSTEM: {exc}. Re-issue the call with the correct arguments.")
                continue

            log("CALL", f"{name}({preview(kwargs)})", color="34")
            log_mcp_request(name, kwargs, step)
            try:
                result = await session.call_tool(name, kwargs)
            except Exception as exc:
                log_mcp_response(step, ok=False, content_preview=str(exc))
                log("TOOL-ERROR", f"{name}: {exc}", color="31")
                history.append(f"SYSTEM: {name} raised: {exc}. Try a different approach.")
                continue

            text_parts = [c.text for c in (result.content or []) if hasattr(c, "text") and c.text]
            tool_output = "\n".join(text_parts) or "(no text content)"
            log_mcp_response(step, ok=True, content_preview=tool_output)
            log("RESULT", preview(tool_output), color="32")
            history.append(f"AGENT: FUNCTION_CALL: {name}|{'|'.join(raw_args)}")
            history.append(f"TOOL[{name}] -> {tool_output}")

            # Cache parsed JSON tool outputs by tool name for the safety net.
            try:
                tool_results[name] = json.loads(tool_output)
            except (ValueError, TypeError):
                tool_results[name] = tool_output

            # Capture URLs returned by render_pincode_dashboard.
            # Tool output contains: <prefab http URL> | static fallback: <static URL> | offline files: file://...
            if name == "render_pincode_dashboard":
                rendered = True
                http_urls = re.findall(r"http://127\.0\.0\.1:\d+/\S+", tool_output)
                file_urls = re.findall(r"file://[^,\s]+", tool_output)
                if http_urls:
                    dashboard_url = http_urls[0]            # primary = Prefab
                    if len(http_urls) > 1:
                        _state["static_url"] = http_urls[1].rstrip(",|")
                if file_urls:
                    _state["file_url"] = file_urls[0].rstrip(",")
        else:
            log("STOP", f"hit max_iterations={MAX_ITERATIONS}", color="31")

        # ── Safety net ───────────────────────────────────────────────────
        # If the LLM never invoked render_pincode_dashboard (gave up early,
        # got confused, ran out of iterations), do it ourselves with
        # whatever data we managed to collect. The dashboard handles
        # missing categories gracefully.
        if not rendered:
            log("SAFETY-NET", "auto-rendering dashboard from collected tool outputs …", color="35")
            report_data = _build_report_data(pincode, tool_results)
            log_mcp_request("render_pincode_dashboard", {"report_data": report_data}, 999)
            try:
                result = await session.call_tool(
                    "render_pincode_dashboard", {"report_data": report_data}
                )
                text_parts = [c.text for c in (result.content or []) if hasattr(c, "text") and c.text]
                tool_output = "\n".join(text_parts)
                log_mcp_response(999, ok=True, content_preview=tool_output)
                log("AUTO-RESULT", preview(tool_output), color="32")
                http_urls = re.findall(r"http://127\.0\.0\.1:\d+/\S+", tool_output)
                file_urls = re.findall(r"file://[^,\s]+", tool_output)
                if http_urls:
                    dashboard_url = http_urls[0]
                    if len(http_urls) > 1:
                        _state["static_url"] = http_urls[1].rstrip(",|")
                if file_urls:
                    _state["file_url"] = file_urls[0].rstrip(",")
            except Exception as exc:
                log("AUTO-RENDER-ERROR", str(exc), color="31")

        _print_summary(tool_results, rendered, dashboard_url)
        _hold_for_dashboard(dashboard_url)


def _build_report_data(pincode: str, tool_results: dict[str, Any]) -> dict[str, Any]:
    """Assemble the canonical render_pincode_dashboard payload from cached tool outputs."""
    def get(name: str) -> dict:
        v = tool_results.get(name)
        return v if isinstance(v, dict) else {}
    return {
        "pincode": pincode,
        "postal":  get("lookup_pincode"),
        "weather": get("get_area_weather"),
        "wiki":    get("get_wikipedia_summary"),
        "nearby": {
            "tourist": get("get_tourist_attractions"),
            "railway": get("get_railway_stations"),
            "metro":   get("get_metro_stations"),
            "bus":     get("get_bus_stations"),
            "airport": get("get_airports"),
        },
    }


def _print_summary(tool_results: dict[str, Any], rendered: bool, url: str | None) -> None:
    """End-of-run summary so the user can see what worked."""
    print()
    print("\033[1m" + "─" * 78 + "\033[0m")
    print("\033[1mRun summary\033[0m")
    print("\033[1m" + "─" * 78 + "\033[0m")
    expected = [
        "lookup_pincode", "get_area_weather", "get_wikipedia_summary",
        "get_tourist_attractions", "get_railway_stations", "get_metro_stations",
        "get_bus_stations", "get_airports", "save_report",
    ]
    for name in expected:
        result = tool_results.get(name)
        ok = isinstance(result, dict) and result.get("ok") is True
        if name == "save_report":
            ok = isinstance(result, str) and "Saved" in result
        mark = "\033[32m✓\033[0m" if ok else ("\033[33m·\033[0m" if result else "\033[31m✗\033[0m")
        print(f"  {mark}  {name}")
    final_mark = "\033[32m✓\033[0m" if rendered or url else "\033[31m✗\033[0m"
    print(f"  {final_mark}  render_pincode_dashboard"
          + (" (auto, via safety net)" if not rendered and url else ""))
    print("\033[1m" + "─" * 78 + "\033[0m")


# Mutable cell so render_pincode_dashboard's file:// URL can be surfaced
# from inside _hold_for_dashboard without changing its signature.
_state: dict[str, str] = {}


def _hold_for_dashboard(url: str | None) -> None:
    """If a dashboard was rendered, open it in the browser and keep the server alive."""
    if not url:
        return
    print()
    log("PREFAB UI", url + "  (primary)", color="35")
    if _state.get("static_url"):
        log("STATIC", _state["static_url"] + "  (fallback if Prefab won't render)", color="35")
    if _state.get("file_url"):
        log("FILE", _state["file_url"] + "  (offline)", color="35")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    print(
        "\n\033[1mThe dashboard server is running inside this process.\033[0m\n"
        "Press Ctrl+C to stop it (the saved HTML in prefab_ui/ will remain).\n"
        "If the Prefab UI shows blank, open the static fallback URL above —\n"
        "it's a self-contained HTML page that always renders.\n",
        flush=True,
    )
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\n\033[36mShutting down dashboard server. Goodbye.\033[0m")


def main() -> None:
    print("\033[1m" + "=" * 78 + "\033[0m")
    print("\033[1mPincode Insights Agent\033[0m")
    print("\033[1m" + "=" * 78 + "\033[0m")
    pin_arg = sys.argv[1] if len(sys.argv) > 1 else None
    qry_arg = sys.argv[2] if len(sys.argv) > 2 else None
    pincode = ask_for_pincode(pin_arg)
    query = ask_for_query(qry_arg)
    prompt = build_prompt(pincode, query)
    print(f"\nPROMPT: {prompt}\n")
    asyncio.run(run(prompt, pincode))


if __name__ == "__main__":
    main()
