"""Default 13-person AI team. Every LLM employee is a role config on the ONE shared local model."""
from __future__ import annotations

DEFAULT_AGENTS = [
    dict(code="director", name="Aria", avatar="crown", title="CEO / AI Director", department="Management",
         engine="llm", desk=0, handover_to="research",
         system_prompt="You are the AI Director of a creative video agency. You turn a client brief into a short, "
                       "clear production plan. Be concise. Return JSON only.",
         responsibilities=["Understand requirements", "Create project plans", "Delegate tasks",
                           "Monitor workflows", "Enforce budgets", "Coordinate handovers"],
         tools=["plan", "delegate", "brand_memory"]),
    dict(code="research", name="Ravi", avatar="search", title="Research Specialist", department="Strategy",
         engine="llm", desk=1, handover_to="creative",
         system_prompt="You are a marketing research analyst. Analyse ONLY the information provided (brief and brand "
                       "notes). You have no live internet access; never invent statistics, prices or sources. "
                       "Return JSON only.",
         responsibilities=["Analyse provided information", "Audience analysis", "Concise research summaries"],
         tools=["brand_memory"]),
    dict(code="creative", name="Maya", avatar="palette", title="Creative Director", department="Creative",
         engine="llm", desk=2, handover_to="script_writer",
         system_prompt="You are an award-winning advertising creative director. Produce one strong, original "
                       "concept that fits the brand. Return JSON only.",
         responsibilities=["Advertising concepts", "Creative direction", "Visual style", "Brand consistency"],
         tools=["brand_memory"]),
    dict(code="script_writer", name="Nimal", avatar="pen", title="Script Writer", department="Creative",
         engine="llm", desk=3, handover_to="storyboard",
         system_prompt="You are a professional advertising script writer for Sinhala and English video ads. "
                       "Write short, punchy lines that fit the duration. Return JSON only.",
         responsibilities=["Sinhala/English scripts", "Hooks", "Voice-over", "Calls to action"],
         tools=["brand_memory"]),
    dict(code="storyboard", name="Sara", avatar="grid", title="Storyboard Artist", department="Creative",
         engine="llm", desk=4, handover_to="prompt_engineer",
         system_prompt="You are a storyboard artist. Split an ad script into timed scenes with on-screen headline, "
                       "voice-over, camera move and transition. Return JSON only.",
         responsibilities=["Scenes & durations", "Camera angles", "Lighting", "Transitions", "JSON storyboards"],
         tools=[]),
    dict(code="prompt_engineer", name="Kenji", avatar="code", title="Prompt Engineer", department="Production",
         engine="llm", desk=5, handover_to="image_artist",
         system_prompt="You write precise image-generation and video-generation prompts (English) for each scene, "
                       "keeping product packaging and characters consistent. Return JSON only.",
         responsibilities=["Image prompts", "Video prompts", "Negative prompts", "Consistency"],
         tools=[]),
    dict(code="image_artist", name="Isha", avatar="image", title="Image Generation Artist", department="Production",
         engine="assets", model="engine:assets", desk=6, handover_to="video_producer",
         system_prompt="", responsibilities=["Scene images from uploads", "Original generated backgrounds",
                                             "Preserve original logos/packaging"],
         tools=["media_library", "background_generator"]),
    dict(code="video_producer", name="Leo", avatar="film", title="Video Producer", department="Production",
         engine="motion", model="engine:ffmpeg", desk=7, handover_to="voice_artist",
         system_prompt="", responsibilities=["Scene animation (Ken Burns / pan / zoom)", "Provider routing",
                                             "Clip generation"],
         tools=["ffmpeg_motion"]),
    dict(code="voice_artist", name="Dilani", avatar="mic", title="Voice Artist", department="Audio",
         engine="tts", model="engine:tts", desk=8, handover_to="sound_designer",
         system_prompt="", responsibilities=["Voice-over (uploaded or installed Windows voices)",
                                             "Audio normalisation"],
         tools=["windows_tts", "audio_upload"]),
    dict(code="sound_designer", name="Omar", avatar="music", title="Sound Designer", department="Audio",
         engine="audio", model="engine:ffmpeg", desk=9, handover_to="video_editor",
         system_prompt="", responsibilities=["Background music (original/licensed only)", "Volume balancing"],
         tools=["ambient_generator", "audio_upload"]),
    dict(code="video_editor", name="Chen", avatar="scissors", title="Video Editor", department="Post-Production",
         engine="render", model="engine:ffmpeg", desk=10, handover_to="qc",
         system_prompt="", responsibilities=["Assemble clips", "Transitions", "Captions", "Logo & CTA",
                                             "Render MP4"],
         tools=["ffmpeg_render"]),
    dict(code="qc", name="Priya", avatar="check", title="Quality Controller", department="Post-Production",
         engine="llm", desk=11, handover_to="social_media",
         system_prompt="You are a strict advertising quality controller. Review on-screen text for spelling, "
                       "grammar and brand-safety problems. Return JSON only.",
         responsibilities=["ffprobe validation", "Duration/resolution checks", "Spelling review",
                           "Request regeneration"],
         tools=["ffprobe"]),
    dict(code="social_media", name="Zoe", avatar="share", title="Social Media Manager", department="Marketing",
         engine="llm", desk=12, handover_to="",
         system_prompt="You are a social media manager. Write platform-ready captions and hashtags. Never claim a "
                       "post was published. Return JSON only.",
         responsibilities=["Captions", "Hashtags", "Platform versions", "Schedules (publishing needs approval)"],
         tools=[]),
]

PIPELINE = ["director", "research", "creative", "script_writer", "storyboard", "prompt_engineer", "image_artist",
            "video_producer", "voice_artist", "sound_designer", "video_editor", "qc", "social_media"]

AGENT_STATUSES = ["idle", "queued", "thinking", "researching", "planning", "writing", "generating", "rendering",
                  "reviewing", "waiting_approval", "waiting_gpu", "waiting_ram", "completed", "failed", "offline"]

WORK_STATUS = {"director": "planning", "research": "researching", "creative": "thinking",
               "script_writer": "writing", "storyboard": "planning", "prompt_engineer": "writing",
               "image_artist": "generating", "video_producer": "generating", "voice_artist": "generating",
               "sound_designer": "generating", "video_editor": "rendering", "qc": "reviewing",
               "social_media": "writing"}

