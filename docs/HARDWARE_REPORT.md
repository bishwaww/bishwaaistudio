# Hardware Report

Detected on 2026-11-28 with PowerShell CIM, `nvidia-smi`, NVML (`nvidia-ml-py`) and tool version checks.

| Item | Detected value |
|---|---|
| Laptop | HP Victus by HP Gaming Laptop 15-fa1xxx |
| CPU | 13th Gen Intel Core i5-13420H, 8 cores / 12 threads |
| GPU | NVIDIA GeForce RTX 4050 Laptop GPU |
| Dedicated VRAM | 6141 MiB total; ~1.4–1.6 GB already used by Windows/desktop apps at idle → **~4.5 GB free** |
| GPU temperature (idle) | 46–51 °C |
| NVIDIA driver | 617.14 (CUDA UMD 13.4) |
| System RAM | 15.65 GB total. **Only ~1.1 GB free at the time of detection** (browsers, Claude, Edge WebView using several GB) |
| Storage | Samsung MZVL2512HCJQ NVMe **SSD** 512 GB (C: 25.4 GB free, D: 20.1 GB free); external HDD F: 112 GB free |
| OS | Windows 11 Pro, 10.0.26300 (build 26300), 64-bit |
| Python | No system Python (only the Microsoft Store alias). `uv` 0.12.23 provides CPython 3.12.15 for the app venv |
| Node.js | v24.19.0 (npm present) |
| Git | 2.55.0.windows.5 |
| FFmpeg | 9.0.2 full build (gyan.dev) with libass, HarfBuzz, FriBidi, FreeType |
| NVENC | `h264_nvenc`, `hevc_nvenc`, `av1_nvenc` listed **and an actual h264_nvenc test encode succeeded** |
| Ollama | Not installed at start → installed via winget (`Ollama.Ollama` 0.40.19) with user approval |
| Sinhala fonts | Nirmala UI and Iskoola Pota present in C:\Windows\Fonts |
| TTS voices | Microsoft David (en-US, male), Microsoft Zira (en-US, female). **No Sinhala voice installed** |

## Engineering consequences

* Effective VRAM budget for the LLM is ~4.5 GB, not 6 GB, because the desktop already holds ~1.5 GB.
* Effective free RAM is low while browsers are open. The resource manager therefore waits when RAM
  usage crosses 90 % or available RAM falls below 1.5 GB, and only one heavy job runs at a time.
* NVENC is used for every encode; libx264 (4 threads, below-normal priority) is the automatic fallback.
* The app and its media live on the NVMe SSD (D:). D: has ~20 GB free, so keep an eye on exports.
* Sinhala on-screen text is rendered through libass + HarfBuzz with Nirmala UI (verified visually,
  see VIDEO_RENDER_BENCHMARK.md). Sinhala narration requires an uploaded voice-over.
