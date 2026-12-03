"""Catálogo de modelos candidatos. Vídeo: VRAM medida en la A40 (ver docs/VALIDACION_COMFYUI.md). Resto: ESTIMACIONES: se usan sólo para el control de concurrencia y deben calibrarse en la A40 real."""
MODELS = {
    "image": {"family": "sdxl-anime", "vram_mb": 9000, "workflow": "image_anime_sdxl",
              "candidates": ["Animagine XL 4.0 (OpenRAIL++)", "Illustrious XL / NoobAI-XL (licencias propias; revisar)"]},
    "video": {"family": "wan22", "vram_mb": 38000,  # MEDIDO en A40: pico 37,7 GB (Wan2.2 14B fp8 + LoRA, 832x480, 81 fotogramas)
               "workflow": "video_wan22_i2v",
              "candidates": ["Wan 2.2 I2V A14B fp8 (Apache-2.0)", "Wan 2.2 TI2V 5B (Apache-2.0, menor VRAM)",
                             "LTX-Video (licencia propia, rápido)", "HunyuanVideo-I2V (licencia Tencent restringe regiones)"]},
    "tts": {"family": "tts", "vram_mb": 0, "candidates": ["Piper (MIT, CPU)", "Kokoro-82M (Apache-2.0, CPU/GPU)", "F5-TTS (clonación; licencia de pesos CC-BY-NC)"]},
    "music": {"family": "music", "vram_mb": 6000, "candidates": ["ACE-Step (Apache-2.0)", "MusicGen (pesos CC-BY-NC)"]},
    "sfx": {"family": "sfx", "vram_mb": 4000, "candidates": ["Stable Audio Open (licencia comunitaria)", "AudioGen"]},
}


def vram_for(kind: str) -> int:
    return MODELS.get(kind, {}).get("vram_mb", 0)


def family_for(kind: str) -> str:
    return MODELS.get(kind, {}).get("family", "")
