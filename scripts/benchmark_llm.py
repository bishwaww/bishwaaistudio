"""Measure the local model for real and write docs/LOCAL_AI_BENCHMARK.md.

Usage: backend\\.venv\\Scripts\\python scripts\\benchmark_llm.py [model] [runs]
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:11434"
MODEL = sys.argv[1] if len(sys.argv) > 1 else "qwen3.5:4b"
RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 5


def vram_used_mb() -> int:
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout.strip()
    return int(out.splitlines()[0])


def chat(c: httpx.Client, content: str, schema=None, num_ctx=4096, num_predict=512, think=False):
    body = {"model": MODEL, "messages": [{"role": "system", "content": "You are an advertising script writer. "
                                          "Return valid JSON only."}, {"role": "user", "content": content}],
            "stream": False, "format": schema or "json", "think": think, "keep_alive": "2m",
            "options": {"num_ctx": num_ctx, "num_predict": num_predict, "temperature": 0.3}}
    t = time.monotonic()
    r = c.post("/api/chat", json=body)
    r.raise_for_status()
    d = r.json()
    d["_wall"] = time.monotonic() - t
    return d


def main() -> None:
    c = httpx.Client(base_url=BASE, timeout=600)
    show = c.post("/api/show", json={"model": MODEL}).json()
    details = show.get("details", {})
    mi = show.get("model_info", {})
    ctx_max = next((v for k, v in mi.items() if k.endswith("context_length")), None)
    tags = {m["name"]: m for m in c.get("/api/tags").json()["models"]}
    size_gb = round(tags.get(MODEL, {}).get("size", 0) / 1e9, 2)
    caps = show.get("capabilities", [])

    c.post("/api/generate", json={"model": MODEL, "keep_alive": 0})  # cold start
    time.sleep(2)
    vram0, ram0 = vram_used_mb(), psutil.virtual_memory().used / 2**30

    ready = chat(c, 'Reply with {"status": "LOCAL_AI_READY"}', num_predict=32)
    ready_ok = "LOCAL_AI_READY" in ready["message"]["content"]
    load_s = ready.get("load_duration", 0) / 1e9
    ps = c.get("/api/ps").json()["models"]
    loaded = next((m for m in ps if m["name"] == MODEL), {})
    vram1, ram1 = vram_used_mb(), psutil.virtual_memory().used / 2**30

    schema = {"type": "object", "properties": {"scenes": {"type": "array", "items": {"type": "object", "properties": {
        "headline": {"type": "string"}, "voiceover": {"type": "string"}, "duration": {"type": "number"}},
        "required": ["headline", "voiceover", "duration"]}}}, "required": ["scenes"]}
    prompts = [
        "Create a 15-second storyboard (4 scenes) for a tea advertisement. Return JSON: scenes.",
        "Create a 10-second storyboard (3 scenes) for a clothing brand. Return JSON: scenes.",
        "Create a 15-second storyboard (4 scenes) in Sinhala (සිංහල) for Ceylon tea. Return JSON: scenes.",
        "Create a 30-second storyboard (6 scenes) for a university recruitment ad. Return JSON: scenes.",
        "Create a 15-second storyboard (4 scenes) for an AI creative studio. Return JSON: scenes.",
    ]
    rows, valid, peak_vram = [], 0, vram1
    for i in range(RUNS):
        d = chat(c, prompts[i % len(prompts)], schema=schema, num_predict=768)
        ok = False
        try:
            j = json.loads(d["message"]["content"])
            ok = isinstance(j.get("scenes"), list) and len(j["scenes"]) > 0
        except Exception:
            pass
        valid += ok
        peak_vram = max(peak_vram, vram_used_mb())
        ev, evd = d.get("eval_count", 0), d.get("eval_duration", 1) / 1e9
        pe, ped = d.get("prompt_eval_count", 0), max(d.get("prompt_eval_duration", 1) / 1e9, 1e-6)
        rows.append({"run": i + 1, "prompt_tokens": pe, "prompt_tps": round(pe / ped, 1), "output_tokens": ev,
                     "output_tps": round(ev / evd, 1) if evd else 0, "wall_s": round(d["_wall"], 2), "json_ok": ok,
                     "sample": d["message"]["content"][:160]})
    ram_peak = psutil.virtual_memory().used / 2**30
    # unload + verify release
    c.post("/api/generate", json={"model": MODEL, "keep_alive": 0})
    time.sleep(3)
    vram_after = vram_used_mb()

    size_vram = loaded.get("size_vram", 0) / 1e9
    total = loaded.get("size", 0) / 1e9
    split = "100% GPU" if total and abs(size_vram - total) < 0.05 else (
        f"{round(100 * size_vram / total)}% GPU / {100 - round(100 * size_vram / total)}% CPU" if total else "unknown")
    avg_tps = round(sum(r["output_tps"] for r in rows) / len(rows), 1)
    res = {"model": MODEL, "size_gb": size_gb, "details": details, "capabilities": caps, "ctx_max": ctx_max,
           "ready_ok": ready_ok, "ready_reply": ready["message"]["content"][:80], "load_s": round(load_s, 2),
           "vram_before_mb": vram0, "vram_loaded_mb": vram1, "vram_peak_mb": peak_vram, "vram_after_unload_mb": vram_after,
           "ram_before_gb": round(ram0, 2), "ram_loaded_gb": round(ram1, 2), "ram_peak_gb": round(ram_peak, 2),
           "ps": loaded, "split": split, "avg_output_tps": avg_tps, "json_valid": f"{valid}/{RUNS}", "runs": rows}
    out = ROOT / "storage" / f"benchmark-{MODEL.replace(':', '_')}.json"
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "runs"}, indent=1, ensure_ascii=False))
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
