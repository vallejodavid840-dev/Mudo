"""Configuración. Fuente: variables de entorno RT_* y (opcional) data/config.json.
Las credenciales NUNCA se guardan en disco: solo se leen del entorno."""
from __future__ import annotations
import json, os
from dataclasses import dataclass, field, fields
from pathlib import Path


def _env(name, default, cast=str):
    v = os.environ.get(name)
    if v is None:
        return default
    if cast is bool:
        return v.lower() in ("1", "true", "yes", "on")
    return cast(v)


@dataclass
class Settings:
    data_dir: Path = Path("data")
    # --- cola / concurrencia ---
    gpu_slots: int = 1            # trabajos GPU simultáneos (ComfyUI serializa internamente)
    cpu_slots: int = 4            # QC, montaje, LLM
    vram_budget_mb: int = 44000   # A40 48 GB menos margen
    max_attempts: int = 3         # reintentos técnicos por trabajo
    retry_backoff_s: float = 5.0
    # --- producción ---
    width: int = 1280
    height: int = 720
    fps: int = 24
    keyframe_w: int = 1216          # fotograma clave SDXL en 16:9 (múltiplos de 64); Wan lo reescala al tamaño del vídeo
    keyframe_h: int = 704
    max_clip_seconds: float = 5.0  # duración máxima por plano generado (Wan 2.2 ~5 s)
    native_fps: int = 16           # fps nativo del modelo de vídeo (Wan 2.2); el montaje re-muestrea a `fps`
    max_shot_seconds: float = 15.0  # un plano más largo que max_clip_seconds se genera encadenando clips
    max_repairs_per_shot: int = 3
    qc_sample_fps: float = 8.0
    # --- backends: kind -> nombre ("comfyui" | "command" | "synthetic") ---
    backends: dict = field(default_factory=lambda: {
        "image": "comfyui", "video": "comfyui", "tts": "command", "music": "comfyui", "sfx": "command"})
    video_workflow: str = "video_wan22_i2v_lightning"   # o "video_wan22_i2v" (sin LoRA, 20 pasos, más lento)
    comfy_url: str = "http://127.0.0.1:8188"
    workflows_dir: Path = Path("workflows")
    comfy_models: dict = field(default_factory=lambda: {
        "image_checkpoint": "animagine-xl-4.0.safetensors",
        "wan_high": "Wan2.2/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
        "wan_low": "Wan2.2/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
        "wan_text_encoder": "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        "wan_vae": "wan_2.1_vae.safetensors",
        "music_checkpoint": "ace_step_v1_3.5b.safetensors",
        "wan_lora_high": "Wan2.2-Lightning/wan22_i2v_4steps_high_noise.safetensors",
        "wan_lora_low": "Wan2.2-Lightning/wan22_i2v_4steps_low_noise.safetensors"})
    # plantillas de comando para audio (lista de argumentos, sin shell). Placeholders: {text} {out} {voice} {prompt} {duration}
    audio_commands: dict = field(default_factory=dict)
    # --- LLM (director y QC multimodal). La clave viene SOLO del entorno. ---
    llm_model: str = "claude-sonnet-5-5"
    llm_base_url: str = "https://api.anthropic.com"
    anthropic_api_key: str = ""
    use_vlm_qc: bool = True

    @property
    def db_path(self) -> Path:
        return self.data_dir / "rt.db"

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @classmethod
    def load(cls, data_dir: str | None = None) -> "Settings":
        s = cls()
        s.data_dir = Path(data_dir or _env("RT_DATA_DIR", "data"))
        cfg = s.data_dir / "config.json"
        if cfg.exists():
            raw = json.loads(cfg.read_text())
            names = {f.name for f in fields(cls)}
            for k, v in raw.items():
                if k in names and k != "anthropic_api_key":
                    setattr(s, k, Path(v) if k in ("data_dir", "workflows_dir") else v)
        s.gpu_slots = _env("RT_GPU_SLOTS", s.gpu_slots, int)
        s.cpu_slots = _env("RT_CPU_SLOTS", s.cpu_slots, int)
        s.vram_budget_mb = _env("RT_VRAM_BUDGET_MB", s.vram_budget_mb, int)
        s.comfy_url = _env("RT_COMFY_URL", s.comfy_url)
        s.llm_model = _env("RT_LLM_MODEL", s.llm_model)
        s.llm_base_url = _env("ANTHROPIC_BASE_URL", s.llm_base_url)
        s.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        s.use_vlm_qc = _env("RT_VLM_QC", s.use_vlm_qc, bool)
        s.workflows_dir = Path(_env("RT_WORKFLOWS_DIR", str(s.workflows_dir)))
        s.data_dir.mkdir(parents=True, exist_ok=True)
        s.projects_dir.mkdir(parents=True, exist_ok=True)
        return s
