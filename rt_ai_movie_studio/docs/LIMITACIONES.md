# Limitaciones reales (leer antes de producir)

**No probado en real:** generación con ComfyUI/Wan/SDXL (plantillas sin verificar; solo el cliente HTTP se probó contra un
servidor falso), voces/música/SFX reales, director IA con LLM real (probado con guion fijo `FakeLLM`), inspección multimodal (VLM),
CLIP, rendimiento/VRAM en A40. El e2e usa el backend `synthetic` (señales de prueba), que **no** es IA generativa.

**QC — qué detecta de verdad (probado con vídeos defectuosos reales):** archivo corrupto/duración/resolución, fotogramas negros,
sobreexposición, borrosidad, congelación, corte de escena no previsto, parpadeo, saltos de movimiento, deriva de aspecto respecto
al fotograma clave y paleta de referencia (señal GROSERA por histograma/miniatura), ruptura de continuidad, audio mudo/saturado/
desbordado, inicio tardío de voz, negros/congelaciones en la película final.
**Sólo con ANTHROPIC_API_KEY (VLM, sin probar con modelo real):** rostros/ojos/manos/dedos/anatomía/física/golpes/objetos que
aparecen o desaparecen/duplicados. Sin clave el informe lo declara como "NO verificados"; no se da por aprobado.
**No implementado:** sincronía labial fotograma a fotograma (requiere SyncNet o similar), "sonido no corresponde a la acción".
Umbrales calibrados sólo con vídeos sintéticos: ajustar con material real de Wan (`frames.analyze_video(thr=…)`).

**Otros:** un plano = un clip ≤ `max_clip_seconds` (sin encadenado de clips); consistencia multi-personaje limitada (ver MODELOS);
el límite de VRAM es por estimaciones + `nvidia-smi`; sin autenticación en la web (exponer sólo por el proxy de RunPod);
`audio_commands` del TTS sólo admite argumentos (no stdin).
