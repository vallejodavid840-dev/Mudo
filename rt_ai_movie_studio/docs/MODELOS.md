# FASE 5 — Modelos (criterio de partida, SIN verificar en esta sesión)

| Función | Candidato por defecto | Alternativas | Notas |
|---|---|---|---|
| Imagen anime | SDXL anime (Animagine XL 4.0 u otro checkpoint instalado) | Illustrious/NoobAI | revisar licencia antes de uso comercial |
| Vídeo I2V | Wan 2.2 I2V A14B fp8 (2 expertos) | Wan 2.2 TI2V-5B (menos VRAM), LTX-Video, HunyuanVideo-I2V | A40 48 GB: 14B fp8 con offload de ComfyUI; cifra de VRAM en `registry.py` es estimación |
| Consistencia | fotograma clave generado + hoja de referencia + I2V | IP-Adapter / Qwen-Image-Edit / Wan Animate / LoRA por personaje | hoy se pasa 1 referencia (1.er personaje del plano); multi-personaje fiel requiere LoRA/edición |
| Interpolación | — (no integrada) | RIFE vía ComfyUI | el montaje re-muestrea fps; stutter se repara regenerando |
| Voz | Piper/Kokoro por CLI | F5-TTS (pesos no comerciales) | no integrado; configurar `audio_commands` |
| Música/SFX | por CLI/ComfyUI | ACE-Step, Stable Audio Open | no integrado |

Las plantillas `workflows/*.json` están escritas con nodos núcleo de ComfyUI **sin haberse ejecutado contra un servidor real**.
