"""Extremo a extremo REAL de la fontanería: cola persistente + workers + QC real (OpenCV/ffmpeg) + reparación +
montaje FFmpeg + inspección final. Genera medios con el backend SINTÉTICO (no es IA generativa) y un LLM
con guion fijo (FakeLLM) porque no hay API key ni GPU en CI. Se inyectan defectos reales (parpadeo) en el vídeo."""
import re, subprocess, time
import pytest
from rtstudio.app import Studio
from rtstudio.config import Settings
from rtstudio.qc.media import video_info
from rtstudio.adapters.synthetic import SyntheticBackend
import rtstudio.pipeline as pl

BIBLE = {"title": "Prueba", "logline": "x", "language": "es", "tone": "epic", "style": "anime",
         "characters": [{"id": "aki", "name": "Aki", "role": "hero", "age": "17", "hair": "red spiky", "eyes": "green", "outfit": "blue jacket", "voice": "young"},
                        {"id": "mei", "name": "Mei", "role": "friend", "age": "16", "hair": "black long", "eyes": "brown", "outfit": "white dress", "voice": "calm"}],
         "locations": [{"id": "roof", "name": "Roof", "description": "school rooftop at dusk"}, {"id": "gym", "name": "Gym", "description": "empty gym"}],
         "sequences": [{"id": 1, "title": "A", "summary": "s", "location": "roof", "characters": ["aki", "mei"], "music_mood": "tense", "shots_hint": 3},
                       {"id": 2, "title": "B", "summary": "s", "location": "gym", "characters": ["aki"], "music_mood": "calm", "shots_hint": 2}]}


def shot(action, **kw):
    return {"duration": 2, "location": "roof", "characters": ["aki"], "shot_type": "medium", "camera_move": "static", "action": action,
            "expressions": {}, "dialogue": [], "sfx": [], "transition_out": "cut", **kw}


SEQS = {1: [shot("aki looks at the sky"), shot("mei walks BADONCE", characters=["mei"]), shot("aki runs BADALWAYS")],
        2: [shot("aki enters", location="gym", dialogue=[{"character": "aki", "line": "Hola", "start": 0.2}], sfx=["door slam"], transition_out="dissolve"),
            shot("aki smiles", location="gym")]}


class FakeLLM:
    configured = True
    def json(self, system, user, images=None, max_tokens=0, tries=3):
        if "BIBLIA DE CONTINUIDAD" in user:
            return BIBLE
        sid = int(re.search(r'"id":\s*(\d+)', user.split("Secuencia a desarrollar:")[1]).group(1))
        return {"screenplay": f"guion {sid}", "shots": SEQS[sid]}


class InjectingBackend(SyntheticBackend):
    """Tras generar con el sintético, estropea el vídeo (parpadeo) donde el prompt lo pide."""
    def run(self, kind, params, out_dir):
        files = super().run(kind, params, out_dir)
        if kind == "video":
            pr = params["prompt"]
            bad = "BADALWAYS" in pr or ("BADONCE" in pr and "consistent character design" not in pr)
            if bad:
                src = files[0]; dst = src.with_name("bad_" + src.name)
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", "eq=brightness='if(eq(mod(n,2),0),0.18,-0.18)':eval=frame",
                                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dst)], check=True)
                dst.replace(src)
        return files


@pytest.fixture()
def studio(tmp_path, monkeypatch):
    s = Settings(); s.data_dir = tmp_path; s.projects_dir.mkdir(parents=True, exist_ok=True)
    s.width, s.height, s.fps, s.native_fps = 320, 180, 24, 24
    s.keyframe_w, s.keyframe_h = 320, 180
    s.max_repairs_per_shot = 2; s.retry_backoff_s = 0.1
    s.backends = {k: "synthetic" for k in ("image", "video", "tts", "music", "sfx")}
    s.use_vlm_qc = False
    monkeypatch.setattr(pl, "get_backend", lambda settings, kind: InjectingBackend(settings))
    st = Studio(s); st.llm = FakeLLM(); st.pipe.llm = st.llm; st.pipe.director.llm = st.llm
    st.start(); yield st; st.stop()


def wait(st, pid, timeout=240):
    t = time.time()
    while time.time() - t < timeout:
        p = st.store.project(pid)
        if p["status"] in ("done", "done_with_issues", "error"):
            return p
        time.sleep(0.5)
    raise TimeoutError(st.store.project(pid))


def test_full_film_with_repairs_and_needs_attention(studio):
    st = studio
    pid = st.store.create_project("Prueba", "historia")
    st.pipe.start(pid)
    p = wait(st, pid)
    assert p["status"] == "done_with_issues", p
    shots = {s["id"]: s for s in st.store.shots(pid)}
    assert len(shots) == 5
    # sano: aprobado sin reparar (los aprobados NO se regeneran)
    for sid in ("S01_001", "S02_001", "S02_002"):
        assert shots[sid]["status"] == "approved" and shots[sid]["repairs"] == 0, (sid, shots[sid]["qc"])
        assert st.db.one("SELECT COUNT(*) n FROM jobs WHERE project_id=? AND label=?", (pid, f"video:{sid}"))["n"] == 1
    # defecto transitorio: detectado, reparado y re-aprobado
    assert shots["S01_002"]["status"] == "approved" and shots["S01_002"]["repairs"] == 1
    fixed = [i for i in st.store.issues(pid) if i["shot_id"] == "S01_002"]
    assert fixed and all(i["status"] == "fixed" for i in fixed) and any(i["code"] == "flicker" for i in fixed)
    # defecto persistente: límite de reintentos -> necesita intervención, nunca bucle infinito
    assert shots["S01_003"]["status"] == "needs_attention" and shots["S01_003"]["repairs"] == 2
    open_ = [i for i in st.store.issues(pid) if i["status"] == "needs_attention"]
    assert open_ and {i["shot_id"] for i in open_} == {"S01_003"}
    assert not [i for i in st.store.issues(pid) if i["status"] == "open"]      # nada queda "abierto" sin resolver
    # película final real
    mv = st.store.assets(pid, "movie", "final")[-1]["path"]
    info = video_info(mv)
    assert info["has_audio"] and info["width"] == 320 and 8.0 < info["duration"] < 10.5, info   # 5 planos×2s, menos fundido
    assert (st.store.pdir(pid) / "screenplay.md").exists()
    assert st.q.stats(pid)["video"]["done"] == 5 + 1 + 2   # 5 base + 1 reparación S01_002 + 2 reparaciones S01_003


def test_resume_after_restart(studio, tmp_path, monkeypatch):
    """Producción interrumpida a mitad (proceso muerto con trabajos 'running'): otro proceso la reanuda y termina."""
    st = studio
    pid = st.store.create_project("R", "h")
    st.pool.paused = True
    st.pipe.start(pid)
    time.sleep(1)
    assert [j["status"] for j in st.q.list(pid)] == ["pending"]          # nada corre en pausa; persistido en SQLite
    job = st.q.claim("cpu")                                              # el proceso "muere" con el trabajo en curso
    assert job["kind"] == "direct" and st.q.list(pid)[0]["status"] == "running"
    st.stop()
    st2 = Studio(st.s); st2.llm = FakeLLM(); st2.pipe.llm = st2.llm; st2.pipe.director.llm = st2.llm
    st2.start()                                                          # recover_stale() + reanudación
    try:
        assert wait(st2, pid)["status"] in ("done", "done_with_issues")
    finally:
        st2.stop()


def test_long_shot_is_chained_from_last_frame(studio):
    """Plano de 12 s con max_clip 5 s -> 3 clips de 4 s; cada uno arranca del último fotograma del anterior."""
    st = studio
    calls = []
    orig = InjectingBackend.run
    def spy(self, kind, params, out_dir):
        if kind == "video": calls.append(params["init_image"])
        return orig(self, kind, params, out_dir)
    InjectingBackend.run = spy
    try:
        st.s.max_clip_seconds = 5.0
        pid = st.store.create_project("L", "-")
        st.store.save_bible(pid, BIBLE)
        st.store.save_shots(pid, [{**shot("aki walks"), "id": "S01_001", "seq": 1, "ord": 1, "duration": 12.0},
                                  {**shot("x"), "id": "S02_001", "seq": 2, "ord": 1, "duration": 2.0, "location": "gym"}])
        st.pipe.start(pid)
        assert wait(st, pid)["status"] in ("done", "done_with_issues")
    finally:
        InjectingBackend.run = orig
    sh = st.store.shot(pid, "S01_001")
    assert video_info(sh["video_path"])["duration"] == pytest.approx(12.0, abs=0.5)
    # primer intento: clip 1 desde el fotograma clave; clips 2 y 3 desde el último fotograma del clip anterior
    assert "keyframes" in calls[0] and "_last.png" in calls[1] and "_last.png" in calls[2]


def test_audio_jobs_carry_seed_required_by_workflows(studio):
    """Regresión real: la plantilla ACE-Step exige {{seed}}; música y SFX deben llevarlo."""
    st = studio
    pid = st.store.create_project("S", "-"); st.store.save_bible(pid, BIBLE)
    st.store.save_shots(pid, [{**shot("x", sfx=["door"]), "id": "S01_001", "seq": 1, "ord": 1}, {**shot("y", location="gym"), "id": "S02_001", "seq": 2, "ord": 1}])
    st.pool.paused = True
    st.pipe.plan_production(pid)
    import json
    for r in st.db.q("SELECT params FROM jobs WHERE project_id=? AND kind IN ('music','sfx')", (pid,)):
        assert "seed" in json.loads(r["params"])
