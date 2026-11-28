# Video Render Benchmark

Measured 2026-11-28 on the HP Victus (i5-13420H, RTX 4050 6 GB, 15.65 GB RAM) with FFmpeg 9.0.2 (gyan.dev full).
Script: `scripts/benchmark_render.py` (raw results: `storage/benchmark-render.json`).

Workload: 15 s, 1080×1920, 30 fps, 5 scenes (zoompan Ken Burns, libass text with fade/move animation,
gold accent bar, CTA box), product image on 2 scenes, logo overlay, 4 xfade transitions, synthesized ambient
music, loudness normalisation (EBU R128 −16 LUFS), AAC 160 kb/s, `+faststart`.

| Encoder | Wall time | Real-time factor | File | CPU avg / peak | System RAM peak* | VRAM peak | GPU util peak | GPU temp peak |
|---|---|---|---|---|---|---|---|---|
| **h264_nvenc** (p4, VBR CQ 23) | **9.14 s** | 1.64× | 6.27 MB | 41.8 % / 80.7 % | 14.0 GB | 1961 MB | 27 % | 59 °C |
| libx264 (veryfast, CRF 23, 4 threads) | 13.97 s | 1.07× | 4.54 MB | 50.8 % / 69.7 % | 13.8 GB | 1748 MB | 27 % | 57 °C |

\* Whole-system RAM in use (browsers etc. were open); the render itself adds only a few hundred MB because
scenes are streamed to disk clip-by-clip. VRAM baseline was ~1.6–1.7 GB from the desktop, so NVENC adds ~200 MB.

Observations
* NVENC works and is ~35 % faster; most time is CPU-side filtering (zoompan, libass), as expected — NVENC does
  not GPU-accelerate filters.
* CPU fallback is automatic: if any NVENC encode fails, the rest of the job switches to libx264.
* Scene clips are cached by an input hash; re-rendering after editing one scene re-encodes only that scene plus
  the final concat/mix (verified in `tests/test_core.py::test_render_sinhala_with_logo_and_audio`).
* FFmpeg runs at below-normal priority with no console window to keep the laptop responsive.

## Sinhala typography test

`scripts/sinhala_test.py` → `storage/exports/sinhala-typography-test.mp4` (1080×1920, 30 fps, 9.0 s, NVENC,
AAC audio, rendered in 6.38 s). Frames `storage/exports/sinhala-frame-{1,2,3}.png` were inspected visually:
ශ්‍රී, ක්ෂේත්‍රය, ප්‍රශ්නය, විද්‍යාව (rakaransaya/yansaya via ZWJ), vowel signs (ෙ ේ ො ෞ) and ඥ render with
correct shaping via libass + HarfBuzz using Nirmala UI.
