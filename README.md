# BISHWA AI STUDIO

**Your Autonomous Creative Agency** · Wyzrex & Sigiri Labs

A local-first AI creative agency that runs on a 6 GB-VRAM / 16 GB-RAM laptop. Thirteen AI employees share
**one** local Qwen 3.5 model (via Ollama) to plan, write, storyboard and review video ads, and a local FFmpeg
motion engine renders real MP4 files (Ken Burns, transitions, Sinhala/English text, logo, voice-over, music).

> Mode A output is **locally rendered motion-graphics video**, not generative cinematic AI video.

## Quick start (Windows PowerShell)

```powershell
powershell -ExecutionPolicy RemoteSigned -File .\setup.ps1     # one time; asks before installs/downloads
powershell -File .\start.ps1                                   # opens http://localhost:3000
powershell -File .\stop.ps1
powershell -File .\backup.ps1
```

If your execution policy blocks local scripts, run `Get-Content .\start.ps1 | Out-String | Invoke-Expression`
or unblock the files (`Unblock-File *.ps1`). The scripts never change system-wide policies.

## Architecture

```
React (Vite build) ──HTTP/SSE──> FastAPI (one process: API :8000 + UI :3000)
                                   ├─ Workflow engine (SQLite tasks, leases, retries, recovery)
                                   ├─ Resource Manager (1 LLM slot, 1 GPU lock, 1 render lock, RAM/temp guards)
                                   ├─ Ollama client ── qwen3.5:4b (shared by every agent)
                                   ├─ Optional Claude (Anthropic API, off by default)
                                   ├─ FFmpeg motion engine (NVENC → libx264 fallback, libass Sinhala text)
                                   └─ Windows SAPI TTS (English), uploads for Sinhala voice
```

* **Pipeline:** Director → Research → Creative → Script → Storyboard → Prompt Engineer → Image Artist →
  Video Producer → Voice → Sound → Video Editor (render) → Quality Control → Social Media → Human approval.
* **Storage:** `storage/` (SQLite `studio.db`, uploads, per-project work dirs, `exports/`). Media never goes in git.
* **Security:** localhost-only binding, allow-listed agent tools (no shell), FFmpeg via argument arrays,
  validated uploads with random file names, path-traversal checks, no API keys in the frontend.

## Repository layout

```
backend/   app/{agents,api,orchestration,providers,database,services,resource_manager}, tests/, run.py
frontend/  React + TypeScript + Tailwind (src/pages/*)
storage/   runtime data (ignored by git)
scripts/   helper/benchmark scripts
docs/      hardware report, benchmarks, guides
```

## Development

```powershell
cd backend;  .venv\Scripts\python run.py              # backend + built UI
cd frontend; npm run dev                              # hot-reload UI on :5173 (proxies /api)
cd backend;  .venv\Scripts\python -m pytest tests -q  # tests
```

See `IMPLEMENTATION_STATUS.md` for what is done, verified and still pending, and `docs/` for details.
