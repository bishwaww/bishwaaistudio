# Implementation Status — BISHWA AI STUDIO

Last updated: 2026-11-28. Everything marked ✅ was verified on this laptop (HP Victus, i5-13420H, RTX 4050 6 GB).

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Hardware detection completed | ✅ | `docs/HARDWARE_REPORT.md` |
| 2 | Qwen 3.5 4B downloaded and tested | ✅ | `ollama list` → qwen3.5:4b 3.3 GB Q4_K_M; replied `LOCAL_AI_READY`; `docs/LOCAL_AI_BENCHMARK.md`. 2B fallback not needed (not downloaded) |
| 3 | Frontend connects to real backend | ✅ | SSE live feed, all data from `/api/*` |
| 4 | Operates within measured limits | ✅ | Peak VRAM 5.24/6.14 GB, 100 % GPU, ~0.9 GB headroom; RAM guard tested under real 92 % RAM load |
| 5 | All agents share one model instance | ✅ | One Ollama model, `OLLAMA_MAX_LOADED_MODELS=1`; agents are role configs |
| 6 | Real local inference queue | ✅ | `ResourceManager.llm_slot` (semaphore 1) + GPU lock; `tests/test_core.py` proves peak concurrency 1 |
| 7 | User can create a real video project | ✅ | UI form + API; projects #1–3 |
| 8 | Qwen generates a valid script | ✅ | Project 1 script/hook/CTA (`storage/demo-report` via API) |
| 9 | Qwen generates a structured storyboard | ✅ | JSON-schema constrained; 5/5 valid in benchmark; 4 scenes summing to 15 s |
| 10 | AI employees receive real tasks | ✅ | 13 persisted tasks per project with sender/receiver |
| 11 | Agent handovers work | ✅ | `handover` events; gold lines in AI Office |
| 12 | Office reflects backend activity | ✅ | Screenshot verified: 1 working, others queued / waiting |
| 13 | Product image uploads | ✅ | Project 2 scene 1 uses uploaded pack image |
| 14 | Logo uploads | ✅ | Logo overlay visible in project 2 frame |
| 15 | Audio uploads | ✅ | Uploaded MP3 voice-over mixed into project 2 |
| 16 | FFmpeg generates playable MP4 | ✅ | `storage/exports/bishwa-ai-studio-demo.mp4`: decodes with 0 errors |
| 17 | Preview and download | ✅ | `<video>` player, HTTP range (206) supported, Download button |
| 18 | Projects persist after restart | ✅ | Server restarted mid-workflow; project continued |
| 19 | Failed tasks can be retried | ✅ | Retry endpoint re-ran a failed QC task to completion; automatic bounded retries (2) |
| 20 | Heavy GPU workloads serialized | ✅ | Single GPU lock for LLM + render; Qwen unloaded before render |
| 21 | Paid cloud APIs optional | ✅ | `ALLOW_PAID_APIS=false`, budgets 0, Claude "Not Configured" |
| 22 | Core workflow works without Claude | ✅ | All three test projects used only local Qwen |
| 23 | Starts via PowerShell scripts | ✅ | `setup.ps1`, `start.ps1`, `stop.ps1`, `backup.ps1` all run and tested |
| 24 | Sinhala renders correctly | ✅ | `storage/exports/sinhala-typography-test.mp4` + frames inspected (ZWJ conjuncts, vowel signs) |
| 25 | Benchmarks and limitations documented | ✅ | `docs/LOCAL_AI_BENCHMARK.md`, `docs/VIDEO_RENDER_BENCHMARK.md`, below |

## Demonstration outputs
* `storage/exports/bishwa-ai-studio-demo.mp4`: "Bishwa AI Studio Introduction", 15.000 s, 1080×1920, 30 fps, H.264
  (NVENC), AAC, English, Windows TTS voice (Zira), Qwen-written concept/script/storyboard/captions, QC 9/10. Approved.
* `storage/exports/sinhala-typography-test.mp4`: 9 s Sinhala typography test.
* Project 2 "Sinhala tea ad test": 10 s 1:1 720p Sinhala ad with uploaded image, logo and voice-over.
* Project 3: created from AI Chat ("Create a 10-second English recruitment advertisement for a university client").

## Feature status
| Area | Status |
|---|---|
| Dashboard, AI Office (isometric SVG, live, reduced/static modes, pauses when hidden), AI Chat | ✅ Done |
| Projects, New project, Storyboard/scene editor (edit, duplicate, delete, reorder, lock, regenerate, replace media) | ✅ Done |
| Preview (low-res) and final render, scene clip cache | ✅ Done |
| AI Employees (edit, duplicate, pause, archive/restore, test), Hire Agent | ✅ Done |
| Brand Memory (profiles, docs with FTS5 search, logos/products) with 7 empty example brands | ✅ Done |
| Media Library, Approval Center, Activity Logs, API Usage/costs (USD/LKR), Local Models, Hardware Monitor, Settings | ✅ Done |
| Content Calendar (persisted schedule, recurrence, missed-job detection, run now) | ✅ Done (basic) |
| Workflow Builder | ✅ Done: React Flow editor (add/connect/delete nodes), live backend validation (cycles, reachability, duplicates, paused agents, required upstream steps), save with versioning, read-only templates, run on a project, execution history. Verified in the browser with a branched workflow including a hired agent |
| Inbox, Reports | ⛔ Not implemented (labelled TODO in the UI) |
| Claude integration | 🟡 Code path present (Anthropic SDK, hybrid/cloud routing, fallback to Qwen); **not tested**: no API key |
| Cloud video (Kling/Runway/Veo), ComfyUI image gen, cloud TTS, social publishing | ⛔ Not implemented: shown as "Not Configured"; projects using them are rejected rather than faked |
| Mode C experimental local video diffusion | ⛔ Not implemented (by design for the MVP) |
| Hired agents in the production pipeline | ✅ Placed via the Workflow Builder; they receive upstream outputs (bounded to fit 4096 ctx) |
| Frontend automated tests (Vitest/Playwright) | ⛔ Not written. UI verified manually in a browser; backend has 20 pytest tests |

## Known limitations
* **RAM is the tightest resource.** With browsers open the system sat at 85–92 % RAM. The guard now blocks only
  model loads and renders (≤3 min), not inference on an already-resident model.
* **Sinhala copy quality from the 4B model is mediocre**: valid Unicode and JSON, but wording is often generic or
  odd. QC did not catch the semantic issues. Review Sinhala text before approving.
* **No Sinhala TTS voice** on this machine: Sinhala narration needs an uploaded voice-over.
* Videos are motion graphics from images, text and generated backgrounds, not generative cinematic AI video.
* The hardware profile is machine-wide (one shared model); starting a project with a different profile switches it.
* The first-ever `ollama run` took 98 s (one-time load/initialisation); cold loads afterwards take ~5 s.
* The Ollama tray app did not restart its server after its env vars changed; `start.ps1` starts `ollama serve`
  when nothing is listening on 11434.

## Continuation instructions (next steps)
1. Workflow Builder extras: conditional, retry, scheduled and webhook trigger nodes (not implemented); Calendar jobs still run the default pipeline.
2. Claude: set key/model in `.env`, test Hybrid mode, record costs in `api_usage`.
3. Optional: `ollama pull qwen3.5:2b` and benchmark Eco; benchmark 8192 ctx for Performance.
4. Add Vitest + Playwright smoke tests for New Project → render → approve.
5. Provider adapters (video/image/TTS) against current official docs, with cost preflight and duplicate-submit protection.
