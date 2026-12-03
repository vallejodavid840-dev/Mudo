"""Piloto REAL de 1 minuto (historia de amor). Yo hago de director: biblia + lista de planos escritas a mano,
y el pipeline real (ComfyUI en el pod) produce imágenes, vídeo y música, hace QC y monta el MP4.
Uso: RT_COMFY_URL=https://... python tests_real/pilot_amor.py [directorio_datos]"""
import sys, time, shutil, pathlib, json
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from rtstudio.app import Studio
from rtstudio.config import Settings

d = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/rtpilot"); shutil.rmtree(d, ignore_errors=True)
s = Settings.load(str(d)); s.width, s.height, s.fps, s.native_fps = 832, 480, 16, 16
s.backends = {"image": "comfyui", "video": "comfyui", "tts": "command", "music": "comfyui", "sfx": "command"}
s.max_repairs_per_shot = 1; s.retry_backoff_s = 2; s.keyframe_w, s.keyframe_h = 1216, 704; s.use_vlm_qc = False

HARUKA = {"id": "haruka", "name": "Haruka", "role": "protagonista", "age": "17", "hair": "long chestnut-brown",
          "eyes": "green", "outfit": "white sailor school uniform with a red ribbon and a red hair ribbon",
          "distinguishing": "small beauty mark under left eye", "palette": [], "voice": "voz joven femenina suave"}
REN = {"id": "ren", "name": "Ren", "role": "interés amoroso", "age": "17", "hair": "short messy black",
       "eyes": "dark brown", "outfit": "dark gray school uniform blazer with a loose blue tie",
       "distinguishing": "", "palette": [], "voice": "voz joven masculina tranquila"}
bible = {"title": "Bajo el paraguas", "logline": "Una tarde de lluvia, dos compañeros comparten un paraguas y algo cambia.",
         "language": "es", "tone": "romantic, gentle, warm", "style": "anime, masterpiece, best quality, soft lighting, detailed background",
         "characters": [HARUKA, REN],
         "locations": [
             {"id": "bus_stop", "name": "Parada de autobús", "description": "small bus stop shelter on a quiet street in heavy rain, wet pavement, gray sky", "lighting": "soft overcast rainy light"},
             {"id": "river", "name": "Orilla del río", "description": "riverside path with grass and cherry trees after the rain, puddles reflecting the sky", "lighting": "warm golden sunset light"}],
         "sequences": [
             {"id": 1, "title": "La lluvia", "summary": "Haruka espera el autobús bajo la lluvia; Ren llega corriendo y ella le ofrece su paraguas.", "location": "bus_stop", "characters": ["haruka", "ren"], "music_mood": "gentle romantic piano, soft rain", "shots_hint": 8},
             {"id": 2, "title": "El atardecer", "summary": "Paran las lluvias; caminan por el río y se toman de la mano.", "location": "river", "characters": ["haruka", "ren"], "music_mood": "warm romantic piano and strings", "shots_hint": 7}]}

def sh(sid, seq, ord_, loc, chars, shot_type, cam, action, expr, trans="cut", dur=4.0):
    return {"id": sid, "seq": seq, "ord": ord_, "duration": dur, "location": loc, "characters": chars, "shot_type": shot_type,
            "camera_move": cam, "action": action, "expressions": expr, "dialogue": [], "sfx": [], "transition_out": trans}
shots = [
    sh("S01_001", 1, 1, "bus_stop", ["haruka"], "wide shot", "slow push in", "Haruka stands alone in the bus stop shelter holding her school bag, rain falling heavily outside", {"haruka": "tired"}),
    sh("S01_002", 1, 2, "bus_stop", ["haruka"], "close-up", "static", "she sighs softly and looks up at the rainy sky, raindrops dripping from the roof", {"haruka": "melancholic"}),
    sh("S01_003", 1, 3, "bus_stop", ["ren"], "medium shot", "pan right", "Ren runs through the rain with his bag over his head and dashes into the shelter, soaked", {"ren": "out of breath"}),
    sh("S01_004", 1, 4, "bus_stop", ["haruka", "ren"], "medium two-shot", "static", "they notice each other and their eyes meet, both surprised, standing side by side under the shelter", {"haruka": "surprised", "ren": "surprised"}),
    sh("S01_005", 1, 5, "bus_stop", ["ren"], "close-up", "static", "Ren rubs the back of his neck, embarrassed and blushing, water dripping from his hair", {"ren": "embarrassed"}),
    sh("S01_006", 1, 6, "bus_stop", ["haruka"], "close-up", "static", "Haruka smiles shyly and takes a folded umbrella from her bag", {"haruka": "shy smile"}),
    sh("S01_007", 1, 7, "bus_stop", ["haruka", "ren"], "medium two-shot", "slow zoom in", "she opens the umbrella over both of them, standing close together, both blushing", {"haruka": "blushing", "ren": "blushing"}),
    sh("S01_008", 1, 8, "bus_stop", ["haruka", "ren"], "wide shot from behind", "static", "they walk away together under one umbrella through the rain, backs to camera", {"haruka": "happy", "ren": "happy"}, trans="dissolve"),
    sh("S02_001", 2, 1, "river", ["haruka", "ren"], "wide shot", "slow pan left", "the rain has stopped, golden sunset over the river, the two walk side by side on the riverside path", {"haruka": "calm", "ren": "calm"}),
    sh("S02_002", 2, 2, "river", ["haruka", "ren"], "medium two-shot", "tracking", "they walk and chat, the closed umbrella in Haruka's hand, gentle breeze in their hair", {"haruka": "smiling", "ren": "smiling"}),
    sh("S02_003", 2, 3, "river", ["haruka"], "close-up", "static", "Haruka glances at Ren with a soft blush, sunset light on her face", {"haruka": "blushing"}),
    sh("S02_004", 2, 4, "river", ["ren"], "close-up", "static", "Ren looks away and smiles shyly, cheeks red", {"ren": "shy smile"}),
    sh("S02_005", 2, 5, "river", ["haruka", "ren"], "medium shot", "tilt up", "both stop and look up at a rainbow appearing in the sky above the river", {"haruka": "amazed", "ren": "amazed"}),
    sh("S02_006", 2, 6, "river", ["haruka", "ren"], "close-up on hands", "static", "their hands touch gently and then hold each other", {"haruka": "blushing", "ren": "blushing"}),
    sh("S02_007", 2, 7, "river", ["haruka", "ren"], "wide shot", "slow pull back", "silhouettes of the two holding hands by the river at sunset, petals floating in the air", {"haruka": "happy", "ren": "happy"}, trans="fade"),
]
total_dur = sum(x["duration"] for x in shots)

st = Studio(s).start()
pid = st.store.create_project("Bajo el paraguas (piloto)", bible["logline"])
st.store.save_bible(pid, bible); st.store.save_shots(pid, shots)
t0 = time.time(); st.pipe.start(pid)
print("INICIO piloto: %d planos, %.0fs de película" % (len(shots), total_dur), flush=True)
last = ""
while time.time() - t0 < 3 * 3600:
    p = st.store.project(pid)
    cnt = {}
    for j in st.q.list(pid): cnt[j["status"]] = cnt.get(j["status"], 0) + 1
    line = "t=%5.0fs estado=%s etapa=%s jobs=%s" % (time.time() - t0, p["status"], p.get("stage"), cnt)
    if line != last: print(line, flush=True); last = line
    if p["status"] in ("done", "done_with_issues", "error"): break
    time.sleep(10)
T = time.time() - t0
p = st.store.project(pid)
print("\nFIN estado=%s tiempo_total=%.0fs (%.1f min)" % (p["status"], T, T / 60), flush=True)
for x in st.store.shots(pid):
    print("  plano", x["id"], x["status"], "reparaciones:", x["repairs"], [(dd["code"], dd["severity"]) for dd in ((x["qc"] or {}).get("defects", []))])
by = {}
for j in st.db.q("SELECT kind,status,started,finished,attempts FROM jobs WHERE project_id=?", (pid,)):
    if j["finished"] and j["started"]:
        a = by.setdefault(j["kind"], [0, 0.0]); a[0] += 1; a[1] += j["finished"] - j["started"]
for k, (n, sec) in sorted(by.items()): print("  %-10s n=%d tiempo_GPU/CPU_total=%.0fs (media %.1fs)" % (k, n, sec, sec / n))
print("  incidencias:", [(i["shot_id"], i["code"], i["status"]) for i in st.store.issues(pid)])
mv = st.store.assets(pid, "movie", "final"); print("  película:", mv and mv[-1]["path"], flush=True)
json.dump({"total_s": T, "by_kind": by}, open(str(d / "tiempos.json"), "w"))
st.stop()
