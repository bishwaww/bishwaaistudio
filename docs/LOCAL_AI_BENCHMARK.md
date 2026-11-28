# Local AI Benchmark — qwen3.5:4b

Measured 2026-11-28 with `scripts/benchmark_llm.py` (raw: `storage/benchmark-qwen3.5_4b.json`).
Ollama 0.40.19, NVIDIA driver 617.14, RTX 4050 Laptop 6 GB. Browsers and other apps were open (realistic load).

## Model
| Field | Value |
|---|---|
| Model | `qwen3.5:4b` (official Ollama library), digest `d8b0f5e9760c` |
| Parameters / quantization | 4.2B, **Q4_K_M**, GGUF, family `qwen35` |
| Download size | 3.32 GB (`ollama list`: 3.3 GB) |
| Capabilities | completion, vision, tools, thinking (thinking disabled per request with `think: false`) |
| Max context (model) | 262 144; **configured 4096** (`OLLAMA_CONTEXT_LENGTH=4096`, `num_ctx` per request) |

## Ollama server settings (verified in the server's own config log line)
`OLLAMA_NUM_PARALLEL=1, OLLAMA_MAX_LOADED_MODELS=1, OLLAMA_CONTEXT_LENGTH=4096, OLLAMA_FLASH_ATTENTION=true,
OLLAMA_KV_CACHE_TYPE=q8_0, OLLAMA_KEEP_ALIVE=2m, OLLAMA_HOST=127.0.0.1:11434`

## Results
| Metric | Value |
|---|---|
| `ollama run qwen3.5:4b "Reply with LOCAL_AI_READY"` | Replied `LOCAL_AI_READY` (first CLI run 98 s incl. first-ever load/compile; API warm 0.13 s) |
| Cold load time (after unload) | **5.0 s** |
| CPU/GPU split (`ollama ps`) | **100 % GPU**, 3.08 GB in VRAM, ctx 4096, runner llamacpp |
| VRAM: before load → loaded → peak | 1611 MB → 5237 MB → **5237 MB** of 6141 MB (≈ 0.9 GB headroom) |
| VRAM after unload (`keep_alive: 0`) | **1512 MB** — memory release verified |
| System RAM used: before → loaded → peak | 12.96 → 13.99 → 14.48 GB (of 15.65; whole system) |
| Prompt processing | 419–650 tokens/s |
| Generation speed | **30.7–42.8 tokens/s, average 39.0** |
| Structured JSON (schema-constrained storyboards) | **5/5 valid** |
| Wall time per storyboard | 3.3–12.3 s (133–373 output tokens) |

Per run: (prompt tok, prompt tok/s, output tok, output tok/s, wall s)
1. 50, 650, 170, 39.9, 4.36 · 2. 50, 601, 133, 41.1, 3.34 · 3. 61 (Sinhala), 419, 373, 30.7, 12.33 ·
4. 51, 588, 257, 42.8, 6.14 · 5. 51, 585, 166, 40.5, 4.22

## Decision
* **Balanced profile with qwen3.5:4b is selected.** It fits entirely in VRAM at 4096 context with ~0.9 GB spare.
* `qwen3.5:2b` was **not** downloaded: not needed. If RAM/VRAM pressure appears, run `ollama pull qwen3.5:2b`
  and choose Eco; the app already falls back to it automatically when installed.
* 8192 context (Performance) was not benchmarked yet; at 4096 the headroom is only ~0.9 GB, so treat 8192 as
  likely to spill to CPU until measured.

## Sinhala quality (observed)
Run 3 produced valid Sinhala Unicode in correct JSON, but wording was generic and partly off-topic for a tea ad.
Expect to edit Sinhala copy by hand, use the per-scene Regenerate, or enable optional Claude refinement.
