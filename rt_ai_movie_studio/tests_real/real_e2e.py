"""Prueba REAL (requiere ComfyUI con modelos; NO forma parte de pytest). Uso: RT_COMFY_URL=... python tests_real/real_e2e.py
Fase A: fallo real (modelo Wan inexistente) -> el trabajo falla tras reintentos, el plano queda 'failed' con incidencia.
Fase B: se corrige la config, se reintenta -> el plano se genera, pasa el QC y se monta una película real."""
import json, sys, time, shutil, tempfile, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from rtstudio.app import Studio
from rtstudio.config import Settings

d = pathlib.Path("/tmp/rtreal"); shutil.rmtree(d, ignore_errors=True)
s = Settings.load(str(d)); s.width, s.height, s.fps, s.native_fps = 832, 480, 16, 16
s.backends = {"image": "comfyui", "video": "comfyui", "tts": "command", "music": "comfyui", "sfx": "command"}
s.max_repairs_per_shot = 1; s.retry_backoff_s = 2; s.keyframe_w, s.keyframe_h = 1216, 704; s.use_vlm_qc = False
GOOD = dict(s.comfy_models)
st = Studio(s).start()
pid = st.store.create_project("Prueba real", "-")
st.store.save_bible(pid, {"title": "Prueba real", "language": "es", "tone": "calm", "style": "anime, masterpiece, best quality, soft lighting",
    "characters": [{"id": "aki", "name": "Aki", "age": "17", "hair": "long silver twin-tails", "eyes": "blue", "outfit": "navy blazer school uniform with pink bow",
                    "palette": [], "voice": "x"}],
    "locations": [{"id": "park", "name": "Park", "description": "cherry blossom path in a park", "lighting": "soft spring daylight"}],
    "sequences": [{"id": 1, "title": "A", "summary": "s", "location": "park", "characters": ["aki"], "music_mood": "calm", "shots_hint": 1}]})
st.store.save_shots(pid, [{"id": "S01_001", "seq": 1, "ord": 1, "duration": 2.0, "location": "park", "characters": ["aki"], "shot_type": "medium shot",
    "camera_move": "static", "action": "she smiles and tucks her hair behind her ear, petals drifting in the wind", "expressions": {"aki": "smiling"},
    "dialogue": [], "sfx": [], "transition_out": "dissolve"},
    {"id": "S01_002", "seq": 1, "ord": 2, "duration": 8.0, "location": "park", "characters": ["aki"], "shot_type": "medium shot",
     "camera_move": "static", "action": "she turns her head and looks at the cherry blossoms with a gentle smile, wind in her hair", "expressions": {"aki": "gentle smile"},
     "dialogue": [], "sfx": [], "transition_out": "cut"}])

import os
SKIP = os.environ.get("SKIP_FAULT") == "1"
if not SKIP: s.comfy_models["wan_high"] = "Wan2.2/NO_EXISTE.safetensors"           # --- Fase A: fallo real
t0 = time.time(); st.pipe.start(pid)
def wait(pred, timeout):
    while time.time() - t0 < timeout:
        if pred(): return True
        time.sleep(3)
    return False
okA = SKIP or wait(lambda: (st.store.shot(pid, "S01_001") or {}).get("status") == "failed", 600)
print("FASE A  plano failed:", okA, "| t=%.0fs" % (time.time() - t0))
for j in st.q.list(pid): 
    if j["status"] in ("failed", "blocked"): print("  ", j["label"], j["status"], j["attempts"], (j["error"] or "")[:160].replace("\n", " "))
print("  incidencias:", [(i["code"], i["status"]) for i in st.store.issues(pid)])

SKIP or wait(lambda: st.store.project(pid)["status"] in ("done", "done_with_issues", "error"), 300)   # que termine el montaje de la fase A
print("  (fase A cerrada con película parcial, estado:", st.store.project(pid)["status"], ")")
s.comfy_models.update(GOOD)                                           # --- Fase B: recuperación
t1 = time.time()
st.q.retry(project_id=pid)
st.store.update_shot(pid, "S01_001", status="planned"); st.store.set_status(pid, status="producing")
st.pipe.advance(pid)
okB = wait(lambda: st.store.project(pid)["status"] in ("done", "done_with_issues", "error"), 1500)
p = st.store.project(pid)
print("FASE B  estado:", p["status"], "| t=%.0fs" % (time.time() - t1))
for sid in ("S01_001", "S01_002"):
    sh = st.store.shot(pid, sid); print("  plano", sid, sh["status"], "reparaciones:", sh["repairs"], "| qc:", sh["qc"] and sh["qc"]["levels"], [(d["code"], d["severity"]) for d in (sh["qc"] or {}).get("defects", [])])
for j in st.db.q("SELECT label,kind,status,attempts,started,finished,error FROM jobs WHERE project_id=? ORDER BY id", (pid,)):
    dur = round(j["finished"] - j["started"], 1) if j["finished"] and j["started"] else None
    print("   %-26s %-9s intentos=%s %ss %s" % (j["label"], j["status"], j["attempts"], dur, (j["error"] or "")[:60].replace("\n", " ")))
print("  incidencias:", [(i["shot_id"], i["code"], i["status"]) for i in st.store.issues(pid)])
mv = st.store.assets(pid, "movie", "final"); print("  película:", mv and mv[-1]["path"])
st.stop()
