# FASE 2/3 — Arquitectura

```
UI web (rtstudio/web) ──HTTP──▶ app.py (FastAPI)
                                  │ un clic: Pipeline.start()
        ┌─────────────────────────▼──────────────────────────┐
        │ pipeline.py  orquestador                            │
        │  direct → plan_production (miles de JobSpec, 1 tx) │
        └──┬───────────────┬───────────────┬─────────────────┘
 director/ (LLM→biblia,   prompts.py     jobqueue.py + workers.py  (SQLite WAL, persistente)
  guion, planos)          registry.py     prioridad · deps · dedupe · reintentos+backoff · reanudación
                                          · pools gpu/cpu · puerta de VRAM · afinidad de modelo
 adapters/: comfyui (API HTTP, plantillas workflows/*.json) · command (TTS/música/SFX por CLI) · synthetic (SOLO pruebas)
 qc/: A técnico · B fotogramas · C temporal · D identidad (+VLM) · E continuidad · F audio · G película final
 repair.py: defecto→plan escalado (semilla → prompt reforzado → keyframe nuevo + menos movimiento + plano corto)
 assembly.py: FFmpeg por plano → secuencia (cortes/fundidos, música con ducking) → concat sin recodificar
 store.py/db.py: proyectos, planos, activos, incidencias, aprobaciones, eventos · almacenamiento data/projects/<id>/…
```
Decisiones: stdlib+SQLite (sin Redis/Celery); app sin GPU; GPU sólo vía ComfyUI; concurrencia ≠ nº de trabajos enviados;
lo aprobado se registra en `approvals` y su vídeo nunca se regenera; `needs_attention` conserva el mejor candidato.
Los trabajos se identifican por `label` (`video:S01_002`…) para que el avance detecte planos sin salida.
