# Validación real de ComfyUI en RunPod (A40) — informe

Entorno medido: NVIDIA A40 47,7 GB, 50 GB RAM, ComfyUI 0.45.0, PyTorch 2.13+cu132, ComfyUI-Manager 4.2.2, 150 GB de disco.
Acceso: sólo por la API HTTP de ComfyUI (proxy RunPod). Nodos personalizados: únicamente ComfyUI-KJNodes.

## Modelos instalados (por el Manager, catálogo oficial) y estado
| Modelo | Tamaño | Resultado |
|---|---|---|
| Wan 2.2 I2V high+low noise 14B fp8_scaled (Comfy-Org) | 2×14,3 GB | FUNCIONA (vídeo real) |
| umt5_xxl_fp8_e4m3fn_scaled + wan_2.1_vae | 6,7 GB + 0,25 GB | FUNCIONA |
| Animagine XL 4.0 (descargado por el usuario) | ≈7 GB | FUNCIONA — calidad buena, por defecto |
| AbyssOrangeMix3 A1 (SD1.5) | 2,1 GB | Funciona pero calidad insuficiente (manos). Descartado, sigue instalado |

## Mediciones reales
- Imagen SDXL 1024² (hoja de personaje): ≈7,5–8,5 s (la 1.ª vez 181–203 s por cargar el modelo). Keyframe 1216×704: ≈8 s.
- Imagen SD1.5 512×768: 10,4 s; pico VRAM 2,4 GB.
- Vídeo Wan 2.2 I2V 832×480, 33 fotogramas (2 s a 16 fps): **230–236 s**; **pico VRAM ≈37,3 GB** (medido con /system_stats; incluye ≈2,4 GB de otro modelo residente).
  → un plano de 5 s ≈ 10 min con esta configuración (sin LoRA de aceleración, 20 pasos): una película de 10 min (≈120 planos) ≈ 20 h de GPU sin reparaciones. Hay que acelerar (LoRA lightx2v 4 pasos, menos resolución/pasos, o Wan 5B).
- Plantilla `video_wan22_i2v` y `image_anime_sdxl`: `comfy-check` OK (nodos y modelos existen). Ninguna plantilla requirió cambiar nodos.

## Cola masiva de R.T. con ComfyUI real (tests_real/real_e2e.py)
15 trabajos reales encolados: 11 imágenes (hoja, 4 poses, 5 expresiones, escenario), 1 keyframe, 1 vídeo, QC, montaje.
- **Fallo real provocado** (modelo Wan inexistente): ComfyUI respondió HTTP 400; el trabajo se reintentó 3 veces con backoff, quedó `failed`, el QC dependiente `blocked`, el plano `failed` con incidencia `generation_failed`.
- **Recuperación**: tras corregir y reintentar, vídeo real generado (235,6 s), QC A–D aprobado, plano `approved`, película re-montada (MP4 h264 832×480 16 fps + AAC, 2,08 s). 
- Música falló 3× por no estar configurada (esperado, fuera de alcance) y la película lo reporta (`audio_silent`).

## Calidad
- Animagine XL: líneas limpias, hoja de personaje frente/perfil/espalda real, personaje coherente entre imágenes. Defecto: el pelo "silver" sale azul claro.
- Wan 2.2: movimiento natural (pelo, pétalos, expresión), personaje estable en los 33 fotogramas, sin parpadeos detectados. No evaluado: planos largos, acción rápida, varios personajes, manos en movimiento.
- Inspección multimodal (manos/anatomía) NO ejecutada (sin ANTHROPIC_API_KEY).

## Errores encontrados y corregidos
1. Cloudflare del proxy RunPod bloqueaba el User-Agent de urllib (error 1010) → User-Agent propio.
2. Tras fallar un vídeo, el plano quedaba en `planned` (dependiente aún no bloqueado) → `propagate()` + supervisor periódico.
3. Montaje deduplicado para siempre (no se re-ejecutaba tras reintentos) → salt por ejecución.
4. Incidencias de planos ya aprobados seguían abiertas → se resuelven al aprobar.
5. Keyframes verticales recortaban el vídeo → keyframes 1216×704 (16:9).
6. Error mío: llamé a `queue/reset` del Manager al sondear (vació la cola, no se perdió nada instalado).

## Qué falta para una película completa
Velocidad de vídeo (ver arriba); voces, música, SFX (no integrados); LLM director con clave real y prueba con historia larga; QC multimodal con clave; consistencia multi-personaje (hoy una referencia, sin IP-Adapter/LoRA); corrección de manos (FaceDetailer/Impact Pack no instalado); color de pelo; planos >5 s (encadenado de clips); control de VRAM con ComfyUI (el 14B ocupa ≈35 GB: no correr dos vídeos a la vez); calibrar umbrales de QC con más material real.
