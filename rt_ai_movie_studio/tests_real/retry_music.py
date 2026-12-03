"""Reanuda el proyecto de /tmp/rtreal: reintenta solo los trabajos fallidos (p.ej. música) y vuelve a montar. Nada aprobado se regenera."""
import sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from rtstudio.app import Studio
from rtstudio.config import Settings
s = Settings.load("/tmp/rtreal"); s.width, s.height, s.fps, s.native_fps = 832, 480, 16, 16
s.backends = {"image": "comfyui", "video": "comfyui", "tts": "command", "music": "comfyui", "sfx": "command"}
st = Studio(s).start()
pid = st.store.projects()[0]["id"]
# solo música: se arreglan sus params para que dependan del backend actual
import json
for r in st.db.q("SELECT id,params FROM jobs WHERE project_id=? AND kind='music'", (pid,)):
    pr = json.loads(r["params"]); pr.setdefault("seed", 11)
    st.db.conn().execute("UPDATE jobs SET params=? WHERE id=?", (json.dumps(pr), r["id"]))
n = st.q.retry(project_id=pid); print("reintentados:", n)
st.store.set_status(pid, status="producing"); st.pipe.advance(pid)
t = time.time()
while time.time() - t < 900 and st.store.project(pid)["status"] not in ("done", "done_with_issues", "error"):
    time.sleep(5)
p = st.store.project(pid); print("estado:", p["status"])
for j in st.db.q("SELECT label,status,attempts,started,finished FROM jobs WHERE project_id=? AND kind IN ('music','assemble','final_qc') ORDER BY id", (pid,)):
    print(" ", j["label"], j["status"], j["attempts"], round((j["finished"] or 0) - (j["started"] or 0), 1))
print("incidencias:", [(i["shot_id"], i["code"], i["status"]) for i in st.store.issues(pid) if i["status"] != "fixed"])
mv = st.store.assets(pid, "movie", "final"); print("película:", mv and mv[-1]["path"]); st.stop()
