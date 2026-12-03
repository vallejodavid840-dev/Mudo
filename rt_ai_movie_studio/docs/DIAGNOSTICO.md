# FASE 1 — Diagnóstico técnico

**Entorno donde se desarrolló y probó (NO es tu máquina RunPod):** contenedor cloud de Claude Code, Linux, 4 CPU, 15 GB RAM,
sin GPU (`nvidia-smi` ausente), sin ComfyUI, Python 3.13, FFmpeg 6.1, Node 22, repo vacío salvo proyectos de escritura previos
(`boss_island`, `rt_temporada1`, `treinta_dias`: no se tocaron).

**Consecuencias:**
- No pude inspeccionar tu instalación de ComfyUI 0.45, sus modelos ni la A40. Nada de lo que depende de ellos está probado en real.
- Sí se probaron en real: cola, workers, QC (OpenCV+FFmpeg), reparación, montaje, API y UI.
- Hay que ejecutar `python -m rtstudio comfy-check` en RunPod antes de la primera producción: lista nodos/modelos que faltan.
- No se instaló ni descargó ningún modelo. No se modificó ningún archivo fuera de `rt_ai_movie_studio/`.
- No se hizo investigación web de repos/modelos en esta sesión: `docs/MODELOS.md` es criterio de partida a verificar.
