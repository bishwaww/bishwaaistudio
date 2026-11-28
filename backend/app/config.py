"""Central configuration loaded from environment / .env (see .env.example)."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT_DIR / ".env"), extra="ignore")

    app_host: str = "127.0.0.1"
    app_port: int = 8000
    frontend_port: int = 3000

    # Local LLM (Ollama)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:4b"
    ollama_fallback_model: str = "qwen3.5:2b"
    ollama_keep_alive: str = "2m"
    llm_context_length: int = 4096
    llm_max_output_tokens: int = 1024
    llm_temperature: float = 0.3
    llm_max_concurrent_requests: int = 1
    llm_request_timeout_seconds: int = 300
    llm_max_retries: int = 2

    # Optional cloud LLM
    intelligence_mode: str = "local"  # local | hybrid | cloud
    anthropic_api_key: str = ""
    anthropic_model: str = ""  # configured by user; never hardcoded

    # Paid API guard rails
    allow_paid_apis: bool = False
    default_project_budget_usd: float = 0
    daily_api_budget_usd: float = 0
    monthly_api_budget_usd: float = 0
    usd_to_lkr: float = 300.0

    # Video defaults
    default_video_width: int = 1080
    default_video_height: int = 1920
    default_video_fps: int = 30
    default_video_duration: int = 15
    default_preview_height: int = 480
    default_language: str = "si"
    default_timezone: str = "Asia/Colombo"
    ffmpeg_cpu_threads: int = 4
    prefer_nvenc: bool = True

    # Resources
    hardware_profile: str = "balanced"  # eco | balanced | performance
    ram_warning_percent: float = 80
    ram_critical_percent: float = 90
    ram_reserve_gb: float = 3.0
    gpu_reserve_mb: int = 900
    gpu_temp_warning_c: int = 85

    # Storage
    storage_dir: Path = ROOT_DIR / "storage"
    max_upload_mb: int = 500

    @property
    def db_path(self) -> Path:
        return self.storage_dir / "studio.db"


settings = Settings()

PROFILES = {
    "eco": {"model": "fallback", "num_ctx": 2048, "preview_height": 360, "export_height": 720, "fps": 24,
            "local_image_generation": False, "office_animation": "reduced"},
    "balanced": {"model": "primary", "num_ctx": 4096, "preview_height": 480, "export_height": 1080, "fps": 30,
                 "local_image_generation": False, "office_animation": "light"},
    "performance": {"model": "primary", "num_ctx": 8192, "preview_height": 480, "export_height": 1080, "fps": 30,
                    "local_image_generation": False, "office_animation": "light"},
}


def storage(*parts: str) -> Path:
    p = settings.storage_dir.joinpath(*parts)
    return p
