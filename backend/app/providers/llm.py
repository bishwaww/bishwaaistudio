"""LLM providers: shared local Ollama instance (default) and optional Anthropic Claude.

Every agent goes through `chat_json()`, which serialises local inference through the
ResourceManager so only ONE Qwen request runs at a time, on ONE loaded model.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

import httpx

from ..config import settings
from ..database.models import ApiUsage, LlmCall, SessionLocal
from ..resource_manager.manager import resources


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- Ollama -----
async def ollama_status() -> dict:
    out: dict[str, Any] = {"reachable": False, "version": None, "models": [], "loaded": []}
    try:
        async with httpx.AsyncClient(base_url=settings.ollama_base_url, timeout=5) as c:
            out["version"] = (await c.get("/api/version")).json().get("version")
            out["models"] = [{"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 2),
                              "details": m.get("details", {})}
                             for m in (await c.get("/api/tags")).json().get("models", [])]
            out["loaded"] = [{"name": m["name"], "size_vram_gb": round(m.get("size_vram", 0) / 1e9, 2),
                              "size_gb": round(m.get("size", 0) / 1e9, 2), "expires_at": m.get("expires_at"),
                              "context_length": m.get("context_length")}
                             for m in (await c.get("/api/ps")).json().get("models", [])]
            out["reachable"] = True
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)
    return out


async def ollama_unload(model: str | None = None) -> None:
    """Release model memory via keep_alive=0 (documented Ollama unload mechanism)."""
    model = model or resources.active_model()
    try:
        async with httpx.AsyncClient(base_url=settings.ollama_base_url, timeout=30) as c:
            await c.post("/api/generate", json={"model": model, "keep_alive": 0})
    except Exception:
        pass


def _installed(models: list[dict], name: str) -> bool:
    return any(m["name"] == name or m["name"] == f"{name}:latest" for m in models)


def extract_json(text: str) -> Any:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


async def _ollama_chat(model: str, system: str, user: str, schema: dict | None, temperature: float,
                       num_ctx: int, num_predict: int) -> tuple[str, dict]:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "format": schema or "json",
        "think": False,
        "keep_alive": settings.ollama_keep_alive,
        "options": {"num_ctx": num_ctx, "num_predict": num_predict, "temperature": temperature},
    }
    async with httpx.AsyncClient(base_url=settings.ollama_base_url,
                                 timeout=settings.llm_request_timeout_seconds) as c:
        r = await c.post("/api/chat", json=body)
    if r.status_code == 404:
        raise LLMError("MODEL_MISSING", f"Model {model} is not installed in Ollama")
    if r.status_code >= 400:
        msg = r.text[:500]
        code = "OOM" if "memory" in msg.lower() else "OLLAMA_ERROR"
        raise LLMError(code, msg)
    data = r.json()
    return data["message"]["content"], data


# ---------------------------------------------------------------- Claude -----
def claude_configured() -> bool:
    from . import claude as cl
    return cl.configured()


async def _claude_chat(system: str, user: str, temperature: float, max_tokens: int) -> tuple[str, dict]:
    from anthropic import AsyncAnthropic
    client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    msg = await client.messages.create(model=settings.anthropic_model, max_tokens=max_tokens,
                                       temperature=temperature, system=system + " Return valid JSON only.",
                                       messages=[{"role": "user", "content": user}])
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    return text, {"input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens}


# ---------------------------------------------------------------- facade -----
async def chat_json(agent: str, system: str, user: str, *, schema: dict | None = None,
                    temperature: float | None = None, project_id: int | None = None,
                    prefer_cloud: bool = False, num_predict: int | None = None,
                    on_wait: Callable[[str], None] | None = None) -> dict:
    """Run one structured-JSON completion. Retries invalid JSON up to llm_max_retries."""
    temperature = settings.llm_temperature if temperature is None else temperature
    num_predict = num_predict or settings.llm_max_output_tokens
    from . import claude as cl
    cs = cl.get_settings()
    if cl.configured() and (cs["mode"] == "claude" or (cs["mode"] == "hybrid" and prefer_cloud)):
        try:
            if on_wait:
                on_wait("thinking")
            return await cl.json_task(agent, system, user, schema, project_id=project_id)
        except cl.ClaudeUnavailable as e:
            from ..services.events import audit
            audit("resource", f"Claude unavailable for {agent} [{e.code}]: {e}. Falling back to local Qwen.",
                  agent=agent, project_id=project_id)
    use_cloud = False  # the legacy path below is local-only now; Claude goes through providers.claude
    last_err: Exception | None = None
    for attempt in range(settings.llm_max_retries + 1):
        t0 = time.monotonic()
        model = settings.anthropic_model if use_cloud else resources.active_model()
        try:
            if use_cloud:
                text, meta = await _claude_chat(system, user, temperature, num_predict)
                _record(agent, f"claude:{model}", project_id, meta.get("input_tokens", 0),
                        meta.get("output_tokens", 0), 0, time.monotonic() - t0, True)
                with SessionLocal() as db:
                    db.add(ApiUsage(provider="anthropic", category="llm", project_id=project_id,
                                    input_tokens=meta.get("input_tokens", 0),
                                    output_tokens=meta.get("output_tokens", 0)))
                    db.commit()
            else:
                # Only gate when the model must be (re)loaded: a resident model needs no new RAM/VRAM.
                st = await ollama_status()
                if not any(m["name"] == model for m in st.get("loaded", [])):
                    await resources.wait_for_resources(on_wait=lambda r: on_wait and on_wait("waiting_ram"),
                                                       max_wait_s=120)
                async with resources.llm_slot(agent, on_wait=lambda k: on_wait and on_wait("queued")):
                    async with resources.gpu_slot(f"llm:{agent}",
                                                  on_wait=lambda k: on_wait and on_wait("waiting_gpu")):
                        if on_wait:
                            on_wait("thinking")
                        num_ctx = resources.profile_settings["num_ctx"]
                        if attempt > 0:  # context reduction on retry
                            num_ctx = max(2048, num_ctx // 2)
                        text, meta = await _ollama_chat(model, system, user, schema, temperature,
                                                        num_ctx, num_predict)
                ev = meta.get("eval_count", 0)
                ev_s = meta.get("eval_duration", 0) / 1e9
                parsed = None
                try:
                    parsed = extract_json(text)
                    ok = isinstance(parsed, dict)
                except Exception:
                    ok = False
                _record(agent, model, project_id, meta.get("prompt_eval_count", 0), ev,
                        meta.get("load_duration", 0) / 1e9, time.monotonic() - t0, ok,
                        tps=(ev / ev_s if ev_s else 0))
                if not ok:
                    raise LLMError("INVALID_JSON", f"Model returned invalid JSON: {text[:200]}")
                return parsed
            parsed = extract_json(text)
            if not isinstance(parsed, dict):
                raise LLMError("INVALID_JSON", "Expected a JSON object")
            return parsed
        except LLMError as e:
            last_err = e
            if e.code == "OOM":
                # Recovery: unload, drop to Eco profile (smaller model / context) and retry.
                await ollama_unload()
                if resources.profile != "eco":
                    resources.profile = "eco"
                    from ..services.events import audit
                    audit("resource", f"Out-of-memory from Ollama; switched to Eco profile ({e})", agent=agent,
                          project_id=project_id)
            elif e.code == "MODEL_MISSING" and model == settings.ollama_model:
                st = await ollama_status()
                if _installed(st["models"], settings.ollama_fallback_model):
                    resources.profile = "eco"
                    continue
                raise
            elif e.code != "INVALID_JSON":
                raise
        except httpx.HTTPError as e:
            last_err = LLMError("OLLAMA_UNREACHABLE", f"Cannot reach Ollama at {settings.ollama_base_url}: {e}")
            if attempt >= settings.llm_max_retries:
                raise last_err from e
        if use_cloud:
            use_cloud = False  # fall back to local Qwen if Claude failed
    raise last_err or LLMError("UNKNOWN", "LLM failed")


def _record(agent, model, project_id, p_tok, o_tok, load_s, total_s, ok, tps=0.0, error=""):
    with SessionLocal() as db:
        db.add(LlmCall(agent=agent, model=model, project_id=project_id, prompt_tokens=p_tok,
                       output_tokens=o_tok, load_seconds=round(load_s, 2), total_seconds=round(total_s, 2),
                       tokens_per_second=round(tps, 1), json_valid=ok, error=error))
        db.commit()
