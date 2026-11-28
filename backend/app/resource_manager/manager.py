"""Central Resource Manager.

All heavy work goes through here:
  * `llm_slot()`   – the single shared local LLM inference slot (default 1 concurrent request)
  * `gpu_slot()`   – exclusive heavy-GPU lock (LLM inference counts as a GPU job; so does local
                     image generation and NVENC rendering)
  * `render_slot()` – one video render at a time
Agents never start GPU jobs themselves; they ask for a slot and show "waiting_gpu" while queued.
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import psutil

from ..config import PROFILES, settings

try:
    import pynvml  # provided by nvidia-ml-py
    pynvml.nvmlInit()
    _NVML = True
except Exception:  # pragma: no cover - depends on host
    _NVML = False


@dataclass
class GpuInfo:
    name: str = "unavailable"
    total_mb: int = 0
    used_mb: int = 0
    free_mb: int = 0
    util_percent: int = 0
    temperature_c: int | None = None
    driver: str = ""
    source: str = "none"


def gpu_info() -> GpuInfo:
    if _NVML:
        try:
            h = pynvml.nvmlDeviceGetHandleByIndex(0)
            mem = pynvml.nvmlDeviceGetMemoryInfo(h)
            util = pynvml.nvmlDeviceGetUtilizationRates(h)
            name = pynvml.nvmlDeviceGetName(h)
            name = name.decode() if isinstance(name, bytes) else name
            drv = pynvml.nvmlSystemGetDriverVersion()
            drv = drv.decode() if isinstance(drv, bytes) else drv
            return GpuInfo(name=name, total_mb=mem.total // 2**20, used_mb=mem.used // 2**20,
                           free_mb=mem.free // 2**20, util_percent=util.gpu,
                           temperature_c=pynvml.nvmlDeviceGetTemperature(h, 0), driver=drv, source="nvml")
        except Exception:
            pass
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free,"
                                  "utilization.gpu,temperature.gpu,driver_version",
                                  "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                 timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            p = [x.strip() for x in out.stdout.strip().split(",")]
            return GpuInfo(name=p[0], total_mb=int(p[1]), used_mb=int(p[2]), free_mb=int(p[3]),
                           util_percent=int(p[4]), temperature_c=int(p[5]), driver=p[6], source="nvidia-smi")
        except Exception:
            pass
    return GpuInfo()


@dataclass
class ResourceManager:
    llm_concurrency: int = settings.llm_max_concurrent_requests
    profile: str = settings.hardware_profile
    accepting_heavy_jobs: bool = True
    pressure_reason: str = ""
    waiting: dict[str, int] = field(default_factory=lambda: {"llm": 0, "gpu": 0, "render": 0})
    active: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._llm = asyncio.Semaphore(max(1, self.llm_concurrency))
        self._gpu = asyncio.Lock()
        self._render = asyncio.Lock()

    # ---- profile ---------------------------------------------------------
    @property
    def profile_settings(self) -> dict:
        return PROFILES.get(self.profile, PROFILES["balanced"])

    def active_model(self) -> str:
        return settings.ollama_fallback_model if self.profile_settings["model"] == "fallback" \
            else settings.ollama_model

    # ---- metrics ---------------------------------------------------------
    def snapshot(self) -> dict:
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(str(settings.storage_dir))
        g = gpu_info()
        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "cpu_count": psutil.cpu_count(logical=True),
            "ram_total_gb": round(vm.total / 2**30, 2), "ram_used_gb": round(vm.used / 2**30, 2),
            "ram_available_gb": round(vm.available / 2**30, 2), "ram_percent": vm.percent,
            "disk_free_gb": round(disk.free / 2**30, 1), "disk_total_gb": round(disk.total / 2**30, 1),
            "gpu": g.__dict__,
            "profile": self.profile, "active_model": self.active_model(),
            "accepting_heavy_jobs": self.accepting_heavy_jobs, "pressure_reason": self.pressure_reason,
            "waiting": dict(self.waiting), "active": dict(self.active),
        }

    def check_pressure(self) -> tuple[bool, str]:
        vm = psutil.virtual_memory()
        avail_gb = vm.available / 2**30
        if vm.percent >= settings.ram_critical_percent:
            return False, f"RAM critical ({vm.percent:.0f}% used)"
        g = gpu_info()
        if g.temperature_c is not None and g.temperature_c >= settings.gpu_temp_warning_c:
            return False, f"GPU temperature {g.temperature_c}°C"
        disk = psutil.disk_usage(str(settings.storage_dir))
        if disk.free < 2 * 2**30:
            return False, "Low disk space (<2 GB free)"
        if avail_gb < settings.ram_reserve_gb * 0.5:
            return False, f"Only {avail_gb:.1f} GB RAM available"
        return True, ""

    async def wait_for_resources(self, on_wait=None, max_wait_s: int = 180) -> None:
        """Block heavy work while the machine is under pressure (bounded wait, then proceed)."""
        start = time.monotonic()
        while True:
            ok, reason = self.check_pressure()
            self.accepting_heavy_jobs, self.pressure_reason = ok, reason
            if ok or time.monotonic() - start > max_wait_s:
                return
            if on_wait:
                on_wait(reason)
            await asyncio.sleep(5)

    # ---- slots -----------------------------------------------------------
    @asynccontextmanager
    async def _slot(self, kind: str, prim, owner: str, on_wait=None):
        locked = prim.locked() if isinstance(prim, asyncio.Lock) else prim._value <= 0  # noqa: SLF001
        if locked and on_wait:
            on_wait(kind)
        self.waiting[kind] += 1
        try:
            await prim.acquire()
        finally:
            self.waiting[kind] -= 1
        self.active[kind] = owner
        try:
            yield
        finally:
            self.active.pop(kind, None)
            prim.release()

    def llm_slot(self, owner: str, on_wait=None):
        return self._slot("llm", self._llm, owner, on_wait)

    def gpu_slot(self, owner: str, on_wait=None):
        return self._slot("gpu", self._gpu, owner, on_wait)

    def render_slot(self, owner: str, on_wait=None):
        return self._slot("render", self._render, owner, on_wait)


resources = ResourceManager()
