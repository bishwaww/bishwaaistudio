from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    brand_id: int | None = None
    objective: str = ""
    product: str = ""
    instructions: str = Field("", max_length=4000)
    target_audience: str = ""
    duration: int = Field(15, ge=3, le=180)
    aspect_ratio: str = "9:16"
    resolution: int = 1080
    fps: int = 30
    language: str = "si"
    visual_style: str = ""
    voice_type: str = "none"
    music: str = "ambient"
    captions: bool = True
    logo: bool = True
    call_to_action: str = ""
    provider: str = "local"
    hardware_profile: str = "balanced"
    budget_usd: float = 0
    automation: str = "auto"
    asset_ids: list[int] = []

    @field_validator("aspect_ratio")
    @classmethod
    def _ar(cls, v: str) -> str:
        if v not in ("9:16", "1:1", "4:5", "16:9"):
            raise ValueError("unsupported aspect ratio")
        return v

    @field_validator("resolution")
    @classmethod
    def _res(cls, v: int) -> int:
        if v not in (360, 480, 720, 1080, 1440):
            raise ValueError("resolution must be 360/480/720/1080/1440 (4K is disabled by default)")
        return v

    @field_validator("fps")
    @classmethod
    def _fps(cls, v: int) -> int:
        if v not in (24, 25, 30):
            raise ValueError("fps must be 24, 25 or 30")
        return v

    @field_validator("language")
    @classmethod
    def _lang(cls, v: str) -> str:
        if v not in ("si", "en"):
            raise ValueError("language must be si or en")
        return v


class SceneIn(BaseModel):
    duration: float | None = Field(None, ge=0.5, le=60)
    description: str | None = None
    headline: str | None = Field(None, max_length=200)
    voiceover: str | None = Field(None, max_length=600)
    image_prompt: str | None = None
    video_prompt: str | None = None
    camera: str | None = None
    transition: str | None = None
    asset_id: int | None = None
    clear_asset: bool = False
    locked: bool | None = None


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    avatar: str = "bot"
    title: str = Field(min_length=1, max_length=100)
    department: str = "Creative"
    description: str = ""
    system_prompt: str = Field("", max_length=4000)
    model: str = "local"
    responsibilities: list[str] = []
    temperature: float = Field(0.3, ge=0, le=1.5)
    context_size: int = 4096
    tools: list[str] = []
    handover_to: str = ""
    max_retries: int = Field(2, ge=0, le=5)
    team: str = "Core Team"

    @field_validator("context_size")
    @classmethod
    def _ctx(cls, v: int) -> int:
        if v not in (2048, 4096, 8192):
            raise ValueError("context must be 2048, 4096 or 8192")
        return v


class BrandIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    company_details: str = ""
    colors: list[str] = []
    typography: str = ""
    product_info: str = ""
    product_prices: str = ""
    contact_numbers: str = ""
    website: str = ""
    social_links: list[str] = []
    target_audience: str = ""
    preferred_language: str = "si"
    brand_voice: str = ""
    guidelines: str = ""
    approved_claims: str = ""
    prohibited_content: str = ""
    character_references: str = ""


class DocIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=20000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    brand_id: int | None = None
    project_id: int | None = None
    asset_ids: list[int] = []


class ScheduleIn(BaseModel):
    title: str
    brand_id: int | None = None
    run_at: datetime
    recurrence: str = "none"
    project_template: dict = {}


class RuntimeSettingsIn(BaseModel):
    hardware_profile: str | None = None
    intelligence_mode: str | None = None
    office_animation: str | None = None
