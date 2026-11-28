# Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Sidebar shows "Qwen not ready" | Ollama not running or model missing | `ollama list`; if missing: `ollama pull qwen3.5:4b`. Start server: `ollama serve` (or the Ollama tray app) |
| Task fails with `OLLAMA_UNREACHABLE` | Ollama stopped | Start Ollama, then click **Retry** on the failed task |
| Task fails with `MODEL_MISSING` | Configured model not pulled | `ollama pull qwen3.5:4b` or set `OLLAMA_MODEL` in `.env` |
| `OOM` errors / very slow generation | VRAM or RAM pressure | App auto-switches to Eco. Close browser tabs, or `ollama pull qwen3.5:2b` and choose Eco in Settings |
| Agents stuck on "Waiting for RAM" | >90 % RAM used | Close other apps; heavy jobs resume automatically (bounded wait of 10 min, then proceeds) |
| `INVALID_JSON` retries | Small model produced malformed JSON | Retried automatically (max 2, with reduced context). Retry manually or edit scenes by hand |
| Render failed (`RENDER_FAILED`) | FFmpeg error | Check `storage/app.log.err` and Activity Logs. NVENC failures automatically fall back to libx264 |
| Sinhala shows boxes | Font missing | Ensure `storage/fonts/Nirmala.ttc` exists (setup.ps1 copies it from Windows) |
| No narration on Sinhala video | No Sinhala TTS voice installed | Upload a Sinhala voice-over (project page → Add voice-over), then **Render final** |
| Port 3000/8000 in use | Another program | Change `FRONTEND_PORT`/`APP_PORT` in `.env` |
| Scheduled job shows **missed** | Laptop/app was off at that time | Click **Run now** in Content Calendar |
| App was closed mid-production | — | Restart: interrupted tasks are re-queued automatically (Activity Logs → `recovery`) |

## Manual recovery commands

```powershell
ollama ps                                  # what is loaded
ollama stop qwen3.5:4b                     # free VRAM
powershell -File .\stop.ps1; powershell -File .\start.ps1
powershell -File .\backup.ps1              # before experimenting
```

## Ollama environment (set for the current user)

`OLLAMA_HOST=127.0.0.1:11434, OLLAMA_NUM_PARALLEL=1, OLLAMA_MAX_LOADED_MODELS=1, OLLAMA_CONTEXT_LENGTH=4096,
OLLAMA_FLASH_ATTENTION=1, OLLAMA_KV_CACHE_TYPE=q8_0, OLLAMA_KEEP_ALIVE=2m`. Quit and restart the Ollama tray app
after changing them. Remove with `[Environment]::SetEnvironmentVariable('NAME', $null, 'User')`.
