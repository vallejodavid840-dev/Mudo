# R.T. AI Movie Studio

Historia → película anime con un clic. App ligera (Python/FastAPI/SQLite, CPU) que orquesta ComfyUI (GPU) mediante una cola
persistente, con control de calidad automático, reparación selectiva y montaje FFmpeg.

## Puesta en marcha en RunPod (A40, imagen runpod/comfyui)
```bash
cd rt_ai_movie_studio
python3 -m venv .venv --system-site-packages && . .venv/bin/activate   # no toca el ComfyUI existente
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...            # director IA + inspección multimodal (solo entorno, nunca en disco)
export RT_COMFY_URL=http://127.0.0.1:8188
python -m rtstudio comfy-check          # PASO OBLIGATORIO: verifica nodos y modelos reales instalados
python -m rtstudio serve --port 8000    # abrir el puerto 8000 en RunPod
```
Configuración opcional en `data/config.json` (modelos, audio, concurrencia). Audio (voces/música/SFX): `audio_commands`
con listas de argumentos, p.ej. `{"audio_commands":{"tts":{"argv":["piper","--model","/models/es.onnx","--output_file","{out}"],"stdin":"{text}"}}}`
(forma lista = sólo argumentos; forma dict añade stdin). Ejemplo no verificado con Piper real.

## Pruebas
`python -m pytest tests -q` (31 pruebas; usan ffmpeg/OpenCV reales; el e2e usa el backend *sintético* de prueba, no IA).

Documentación: `docs/DIAGNOSTICO.md`, `docs/ARQUITECTURA.md`, `docs/MODELOS.md`, `docs/LIMITACIONES.md`.
