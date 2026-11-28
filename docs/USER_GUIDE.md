# User Guide

## Make a video
1. **Projects → New project.** Fill name, brand, instructions, duration, aspect ratio, language.
2. Upload product images and a logo (PNG with transparency looks best). Optional: voice-over and music.
3. **Create & start production.** Watch the team in **AI Office**: one employee at a time uses Qwen; others show
   *Queued* / *Waiting for GPU*. Gold lines are real task handovers.
4. When the Video Editor finishes, Quality Control checks duration/resolution/fps/audio with ffprobe and reviews
   the on-screen text; the project moves to **Awaiting approval**.
5. Review the video on the project page, then **Approve** or **Request changes**. Download the MP4.

## Edit scenes
On the project page each scene card lets you edit headline, voice-over/caption, duration, camera move,
transition and media; **Regenerate (Qwen)** rewrites just that scene; **Lock** protects approved scenes;
↑/↓ reorder. Then **Preview (low-res)** or **Render final**. Unchanged scenes reuse cached clips.

## Chat
Ask Aria (AI Director): "Create a 15-second English recruitment ad for a university client". Pick a brand and
optional attachments; a real project is created and started. With a project selected you can say
"Regenerate scene 3" or "Render it again".

## Team
**AI Employees** lists everyone; **Manage** edits prompts/temperature/context, **Duplicate**, **Pause**,
**Archive/Restore** (core pipeline roles can be paused, not archived). **Hire Agent** adds new roles; they share the
same local model and can be tested from the Office panel.

## Brands
**Brand Memory** stores colours (used as the video palette), voice, guidelines, prohibited content, logos,
product images and knowledge documents (searchable with SQLite FTS5; Research uses the top matches).

## Calendar
Schedule productions (Asia/Colombo time). They run only while the laptop and app are on; missed jobs are
flagged at restart and can be run manually.

## Hardware profiles
Settings → **Eco** (2B model, 2048 ctx, 720p), **Balanced** (default, 4B, 4096 ctx, 1080p), **Performance**
(4B, 8192 ctx). Hardware Monitor shows RAM/VRAM/temperature, loaded model and queue state live.

## Workflow Builder
1. Open **Workflow Builder**. Templates (*Default video production*, *Script & storyboard only*) are read-only;
   edit one and save it under a new name, or click **New blank workflow**.
2. Click employees in **Add node** to place them; drag from a node's bottom handle to another node's top handle
   to hand work over. Select a node or line and press Delete/Backspace to remove it.
3. The right panel validates every change on the backend and shows the execution order. Save is enabled only when
   the workflow is valid. Saving an existing name creates a new version; older versions stay loadable.
4. Pick a project in **Run on project…** and click **Run**. A step starts once every step connected into it has
   finished. Branches are allowed, but local AI and rendering still run one job at a time.
5. Add a **Human approval** node to send a finished video to the Approval Center; without it (or without a video)
   the project ends as *ready*.
Not supported yet: conditional branches, loops, scheduled or webhook triggers.
