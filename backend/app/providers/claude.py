"""Claude (Anthropic API) — the high-quality brain of Bishwa AI Studio.

* Key: DPAPI-encrypted (services.secrets) or ANTHROPIC_API_KEY; never returned to the UI.
* Default model claude-opus-5-5 with adaptive thinking (always on) and an explicit effort level.
* Server-side refusal fallback ("default" routing) is enabled; tell-tale fallback blocks are recorded.
* Stable system prompts are cached (cache_control) to cut repeat cost.
* Every call is costed and counted against a monthly budget the owner sets in Settings.
"""
from __future__ import annotations

import base64
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import anthropic
from sqlalchemy import func, select

from ..database.models import ApiUsage, AppSetting, LlmCall, MediaAsset, SessionLocal
from ..services.secrets import describe, get_secret

KEY_NAME = "anthropic_api_key"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# $ per million tokens (input, output). Cache write = 1.25x input, cache read = 0.1x input (5-minute cache).
PRICING = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
MODELS = [
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5 — best quality (default)"},
    {"id": "claude-fable-5-2", "label": "Claude Fable 5.2 — most capable, 2x price"},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5 — fast, half price"},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5 — quickest, cheapest"},
]
WEB_SEARCH_USD_PER_SEARCH = 0.01

DEFAULTS = {
    "mode": "claude",          # local | hybrid | claude  (claude = every AI step uses Claude, Qwen only as fallback)
    "model": "claude-opus-5-5",
    "chat_model": "claude-opus-5-5",
    "effort": "high",          # quality-first; Opus 5.5 default would be "medium"
    "chat_effort": "high",
    "monthly_budget_usd": 25.0,
    "show_thinking": True,
    "web_search": False,
}


class ClaudeUnavailable(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ settings
def get_settings() -> dict:
    with SessionLocal() as db:
        row = db.get(AppSetting, "claude")
        stored = row.value if row else {}
    return {**DEFAULTS, **stored}


def update_settings(changes: dict) -> dict:
    allowed = set(DEFAULTS)
    cur = get_settings()
    for k, v in changes.items():
        if k not in allowed:
            continue
        if k in ("model", "chat_model") and v not in PRICING:
            raise ValueError(f"Unknown model {v}")
        if k in ("effort", "chat_effort") and v not in ("low", "medium", "high", "xhigh", "max"):
            raise ValueError("effort must be low|medium|high|xhigh|max")
        if k == "mode" and v not in ("local", "hybrid", "claude"):
            raise ValueError("mode must be local|hybrid|claude")
        if k == "monthly_budget_usd":
            v = max(0.0, float(v))
        cur[k] = v
    with SessionLocal() as db:
        row = db.get(AppSetting, "claude")
        if row:
            row.value = {k: cur[k] for k in DEFAULTS}
        else:
            db.add(AppSetting(key="claude", value={k: cur[k] for k in DEFAULTS}))
        db.commit()
    return cur


def api_key() -> str:
    return get_secret(KEY_NAME, "ANTHROPIC_API_KEY")


def key_status() -> dict:
    return describe(KEY_NAME, "ANTHROPIC_API_KEY")


def configured() -> bool:
    return bool(api_key())


def month_spend() -> float:
    since = datetime.now(timezone.utc) - timedelta(days=30)
    with SessionLocal() as db:
        return float(db.scalar(select(func.coalesce(func.sum(ApiUsage.estimated_cost_usd), 0))
                               .where(ApiUsage.provider == "anthropic", ApiUsage.created_at >= since)) or 0)


def usable(for_steps: bool = True) -> tuple[bool, str]:
    s = get_settings()
    if not configured():
        return False, "Claude API key not set (Settings → Claude)"
    if for_steps and s["mode"] == "local":
        return False, "Intelligence mode is Local only"
    spent = month_spend()
    if s["monthly_budget_usd"] and spent >= s["monthly_budget_usd"]:
        return False, f"Monthly Claude budget reached (${spent:.2f} of ${s['monthly_budget_usd']:.2f})"
    return True, ""


def client() -> anthropic.AsyncAnthropic:
    key = api_key()
    if not key:
        raise ClaudeUnavailable("NO_KEY", "Claude API key not set")
    return anthropic.AsyncAnthropic(api_key=key, max_retries=2, timeout=600)


def cost_of(model: str, usage: Any, web_searches: int = 0) -> float:
    pin, pout = PRICING.get(model, PRICING["claude-opus-5-5"])
    u = usage if isinstance(usage, dict) else (usage.to_dict() if hasattr(usage, "to_dict") else {})
    inp = u.get("input_tokens", 0) or 0
    out = u.get("output_tokens", 0) or 0
    cw = u.get("cache_creation_input_tokens", 0) or 0
    cr = u.get("cache_read_input_tokens", 0) or 0
    return round((inp * pin + out * pout + cw * pin * 1.25 + cr * pin * 0.1) / 1e6 + web_searches * WEB_SEARCH_USD_PER_SEARCH, 6)


def record(agent: str, model: str, usage: Any, project_id: int | None, seconds: float, ok: bool = True,
           web_searches: int = 0, category: str = "llm") -> float:
    u = usage if isinstance(usage, dict) else usage.to_dict()
    cost = cost_of(model, u, web_searches)
    with SessionLocal() as db:
        db.add(ApiUsage(provider="anthropic", category=category, project_id=project_id,
                        input_tokens=(u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                        + (u.get("cache_creation_input_tokens") or 0),
                        output_tokens=u.get("output_tokens") or 0, estimated_cost_usd=cost))
        out_t = u.get("output_tokens") or 0
        db.add(LlmCall(agent=agent, model=f"claude:{model}", project_id=project_id,
                       prompt_tokens=u.get("input_tokens") or 0, output_tokens=out_t,
                       total_seconds=round(seconds, 2), tokens_per_second=round(out_t / seconds, 1) if seconds else 0,
                       json_valid=ok))
        db.commit()
    return cost


def _strict(schema: dict) -> dict:
    """Structured outputs need closed objects: add additionalProperties:false + required everywhere."""
    s = dict(schema)
    if s.get("type") == "object":
        props = {k: _strict(v) for k, v in (s.get("properties") or {}).items()}
        s["properties"] = props
        s["required"] = list(props)
        s["additionalProperties"] = False
    elif s.get("type") == "array" and isinstance(s.get("items"), dict):
        s["items"] = _strict(s["items"])
    return s


def _system(text: str) -> list[dict]:
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


async def _stream_final(c: anthropic.AsyncAnthropic, kwargs: dict):
    """Beta stream with server-side fallback; retries once without it if the account rejects the beta."""
    try:
        async with c.beta.messages.stream(**kwargs, betas=[FALLBACK_BETA], fallbacks="default") as stream:
            return await stream.get_final_message()
    except anthropic.BadRequestError as e:
        if "fallback" not in str(e).lower():
            raise
        async with c.beta.messages.stream(**kwargs) as stream:
            return await stream.get_final_message()


# ------------------------------------------------------------------ JSON tasks (pipeline steps)
async def json_task(agent: str, system: str, user: str, schema: dict | None, *, project_id: int | None = None,
                    effort: str | None = None, max_tokens: int = 16000) -> dict:
    ok, why = usable()
    if not ok:
        raise ClaudeUnavailable("UNAVAILABLE", why)
    s = get_settings()
    model = s["model"]
    kwargs: dict[str, Any] = dict(
        model=model, max_tokens=max_tokens, system=_system(system + "\nReturn only the JSON object."),
        messages=[{"role": "user", "content": user}],
        thinking={"type": "adaptive"},
        output_config={"effort": effort or s["effort"]},
    )
    if schema:
        kwargs["output_config"]["format"] = {"type": "json_schema", "schema": _strict(schema)}
    t0 = time.monotonic()
    try:
        msg = await _stream_final(client(), kwargs)
    except anthropic.AuthenticationError as e:
        raise ClaudeUnavailable("AUTH", "Claude API key was rejected") from e
    except anthropic.RateLimitError as e:
        raise ClaudeUnavailable("RATE_LIMIT", "Claude rate limit reached; try again shortly") from e
    except anthropic.APIConnectionError as e:
        raise ClaudeUnavailable("OFFLINE", "Cannot reach the Claude API (internet?)") from e
    except anthropic.APIStatusError as e:
        raise ClaudeUnavailable(f"HTTP_{e.status_code}", str(e)[:300]) from e
    dt = time.monotonic() - t0
    if msg.stop_reason == "refusal":
        record(agent, model, msg.usage, project_id, dt, ok=False)
        raise ClaudeUnavailable("REFUSAL", "Claude declined this request")
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        record(agent, model, msg.usage, project_id, dt, ok=False)
        raise ClaudeUnavailable("INVALID_JSON", f"Claude returned invalid JSON ({msg.stop_reason})")
    record(agent, msg.model or model, msg.usage, project_id, dt)
    return data


# ------------------------------------------------------------------ chat (Claude-desktop style)
CHAT_BASE = (
    "You are Claude inside Bishwa AI Studio, the owner's private creative-agency workspace. Write Sinhala in Sinhala "
    "Unicode script when asked for Sinhala. Be direct and practical. Use Markdown (headings, lists, tables, fenced "
    "code) when it helps."
)


def chat_system() -> str:
    """Base prompt + the owner's companies from the local database (kept out of the code and the repository)."""
    from ..database.models import Workspace
    with SessionLocal() as db:
        ws = list(db.scalars(select(Workspace).order_by(Workspace.kind, Workspace.order)))
    own = [f"{w.name} ({w.tagline})" if w.tagline else w.name for w in ws if w.kind == "own"]
    work = [w.name for w in ws if w.kind == "work"]
    lines = [CHAT_BASE]
    if own:
        lines.append("The owner runs: " + "; ".join(own) + ".")
    if work:
        lines.append("The owner also works as an employee at: " + ", ".join(work) + " (keep that client work separate).")
    return "\n".join(lines)


def _attachment_blocks(asset_ids: list[int]) -> list[dict]:
    blocks = []
    with SessionLocal() as db:
        for aid in asset_ids:
            a = db.get(MediaAsset, aid)
            if not a:
                continue
            p = Path(a.path)
            if not p.exists():
                continue
            mime = a.mime or ""
            if mime in ("image/png", "image/jpeg", "image/webp", "image/gif"):
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                            "data": base64.b64encode(p.read_bytes()).decode()}})
            elif mime == "application/pdf" or p.suffix.lower() == ".pdf":
                blocks.append({"type": "document", "title": a.filename,
                               "source": {"type": "base64", "media_type": "application/pdf",
                                          "data": base64.b64encode(p.read_bytes()).decode()}})
            elif p.suffix.lower() in (".txt", ".md", ".csv", ".json", ".srt"):
                blocks.append({"type": "document", "title": a.filename,
                               "source": {"type": "text", "media_type": "text/plain",
                                          "data": p.read_text(encoding="utf-8", errors="replace")[:400_000]}})
    return blocks


async def chat_stream(history: list[dict], *, system_extra: str = "", model: str | None = None,
                      effort: str | None = None, web_search: bool | None = None) -> AsyncIterator[dict]:
    """Yield {"type": "thinking"|"text"|"status"|"done"|"error", ...}. `history` = API-format messages."""
    ok, why = usable(for_steps=False)
    if not ok:
        yield {"type": "error", "message": why}
        return
    s = get_settings()
    model = model or s["chat_model"]
    use_web = s["web_search"] if web_search is None else web_search
    kwargs: dict[str, Any] = dict(
        model=model, max_tokens=64000, system=_system(chat_system() + ("\n\n" + system_extra if system_extra else "")),
        thinking={"type": "adaptive", "display": "summarized" if s["show_thinking"] else "omitted"},
        output_config={"effort": effort or s["chat_effort"]},
        cache_control={"type": "ephemeral"},
    )
    if use_web:
        kwargs["tools"] = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 5}]
    messages = list(history)
    c = client()
    total_usage: dict[str, int] = {}
    all_content: list[dict] = []
    searches = 0
    t0 = time.monotonic()
    use_fallback = True
    for _round in range(4):  # pause_turn continuations for server tools
        try:
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"} if use_fallback else {}
            async with c.beta.messages.stream(**kwargs, messages=messages, **extra) as stream:
                async for ev in stream:
                    if ev.type == "content_block_start":
                        bt = getattr(ev.content_block, "type", "")
                        if bt == "server_tool_use":
                            yield {"type": "status", "message": "Searching the web…"}
                        elif bt == "fallback":
                            yield {"type": "status", "message": "Switched to a fallback model for this answer"}
                    elif ev.type == "content_block_delta":
                        dt = ev.delta.type
                        if dt == "thinking_delta" and ev.delta.thinking:
                            yield {"type": "thinking", "text": ev.delta.thinking}
                        elif dt == "text_delta":
                            yield {"type": "text", "text": ev.delta.text}
                final = await stream.get_final_message()
        except anthropic.BadRequestError as e:
            if use_fallback and "fallback" in str(e).lower():
                use_fallback = False
                continue
            yield {"type": "error", "message": f"Request rejected: {str(e)[:300]}"}
            return
        except anthropic.AuthenticationError:
            yield {"type": "error", "message": "Claude API key was rejected. Update it in Settings → Claude."}
            return
        except anthropic.RateLimitError:
            yield {"type": "error", "message": "Rate limited by the Claude API. Wait a moment and retry."}
            return
        except anthropic.APIConnectionError:
            yield {"type": "error", "message": "Cannot reach the Claude API. Check the internet connection."}
            return
        except anthropic.APIStatusError as e:
            yield {"type": "error", "message": f"Claude API error {e.status_code}: {str(e)[:300]}"}
            return
        content = [b.to_dict() for b in final.content]
        all_content.extend(content)
        for k, v in (final.usage.to_dict() or {}).items():
            if isinstance(v, int):
                total_usage[k] = total_usage.get(k, 0) + v
        stu = (final.usage.to_dict().get("server_tool_use") or {})
        searches += int(stu.get("web_search_requests") or 0)
        model = final.model or model
        if final.stop_reason == "pause_turn":
            messages = messages + [{"role": "assistant", "content": content}]
            continue
        break
    cost = record("chat", model, total_usage, None, time.monotonic() - t0, web_searches=searches, category="chat")
    yield {"type": "done", "content": all_content, "usage": total_usage, "cost_usd": cost, "model": model,
           "stop_reason": final.stop_reason}


async def test_key(key: str | None = None) -> dict:
    k = key or api_key()
    if not k:
        return {"ok": False, "message": "No key"}
    c = anthropic.AsyncAnthropic(api_key=k, max_retries=0, timeout=30)
    try:
        m = await c.models.retrieve("claude-opus-5-5")
        return {"ok": True, "message": f"Connected. {m.display_name} available."}
    except anthropic.AuthenticationError:
        return {"ok": False, "message": "Key rejected (authentication failed)"}
    except anthropic.APIConnectionError:
        return {"ok": False, "message": "No connection to api.anthropic.com"}
    except anthropic.APIStatusError as e:
        return {"ok": False, "message": f"API error {e.status_code}"}
