# API & Provider Configuration

All paid services are **off by default** (`ALLOW_PAID_APIS=false`, budgets `0`). The full local workflow needs no keys.

## Claude (optional)

Claude Code (used to build this app) is separate from the Anthropic API. A Claude subscription does not include
API credits. To enable:

```
ANTHROPIC_API_KEY=sk-ant-...        # from console.anthropic.com
ANTHROPIC_MODEL=<a current model id from the Anthropic docs>
ALLOW_PAID_APIS=true
DAILY_API_BUDGET_USD=1
```

Restart, then choose **Hybrid** or **Cloud Preferred** in Settings. Hybrid sends only the Creative Director and
QC text review to Claude; everything else stays on Qwen. If Claude fails, the call falls back to Qwen.
Keys are read only by the backend and never sent to the browser. Uploaded media is never sent to Claude.

## Video providers (Kling, Runway, Veo)

Listed as **Not Configured**. No adapter submits jobs yet; projects with a non-local provider are rejected
rather than faked. Adapters must be implemented against each provider's current official documentation.

## Image generation (ComfyUI)

Not installed automatically. Scenes use uploaded images or original generated backgrounds.

## TTS

* Windows SAPI (offline): installed voices are English only on this machine (David, Zira).
* Sinhala: upload MP3/WAV/M4A voice-over per project. No cloud TTS is configured.

## Publishing

No social-media publishing API is connected. Captions/hashtags are prepared and marked `published: false`.
