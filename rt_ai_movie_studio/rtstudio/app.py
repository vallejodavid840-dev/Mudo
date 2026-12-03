"""Aplicación web (FastAPI). La interfaz nunca bloquea: todo el trabajo pesado va por la cola."""
from __future__ import annotations
import json, logging, os, shutil, subprocess
from pathlib import Path
from fastapi import FastAPI, HTTPException, Body
from fastapi.responses import FileResponse, HTMLResponse
from .config import Settings
from .db import DB
from .jobqueue import JobQueue, JobSpec
from .llm import LLM
from .pipeline import Pipeline
from .registry import MODELS
from .store import Store
from .workers import WorkerPool, gpu_free_mb

WEB = Path(__file__).parent / "web"


class Studio:
    """Contenedor de servicios (también usable sin web, p. ej. en tests/CLI)."""
    def __init__(self, settings: Settings):
        self.s = settings
        self.db = DB(settings.db_path)
        self.store = Store(self.db, settings)
        self.q = JobQueue(self.db)
        self.llm = LLM(settings)
        self.pipe = Pipeline(settings, self.db, self.store, self.q, self.llm)
        self.pool = WorkerPool(self.q, self.pipe.handlers(), settings, self.pipe.on_event)

    def _supervise(self):
        import time
        while not self.pool._stop.is_set():
            try:
                for p in self.store.projects():
                    if p["status"] == "producing":
                        self.pipe.advance(p["id"])
            except Exception:
                logging.getLogger("rt.supervisor").exception("supervisor")
            self.pool._stop.wait(5)

    def start(self):
        self.pool.start()
        import threading
        threading.Thread(target=self._supervise, name="supervisor", daemon=True).start()
        for p in self.store.projects():                       # reanudar producciones interrumpidas
            if p["status"] in ("producing", "assembling", "qc_final", "directing"):
                self.pipe.advance(p["id"])
        return self

    def stop(self):
        self.pool.stop()


def create_app(studio: Studio | None = None) -> FastAPI:
    st = studio or Studio(Settings.load()).start()
    app = FastAPI(title="R.T. AI Movie Studio")
    app.state.studio = st

    def P(pid):
        p = st.store.project(pid)
        if not p:
            raise HTTPException(404, "proyecto no encontrado")
        return p

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (WEB / "index.html").read_text()

    # ---- sistema ----
    @app.get("/api/system")
    def system():
        from .adapters.comfyui import ComfyBackend
        ok, msg = ComfyBackend(st.s).available()
        return {"gpu_free_mb": gpu_free_mb(), "vram_budget_mb": st.s.vram_budget_mb, "comfyui": {"ok": ok, "detail": msg, "url": st.s.comfy_url},
                "llm_configured": st.llm.configured, "backends": st.s.backends, "gpu_slots": st.s.gpu_slots, "cpu_slots": st.s.cpu_slots,
                "paused": st.pool.paused, "models": MODELS, "ffmpeg": bool(shutil.which("ffmpeg"))}

    @app.post("/api/system/pause")
    def pause(v: bool = True):
        st.pool.paused = v
        return {"paused": v}

    @app.get("/api/comfy/check")
    def comfy_check():
        from .adapters.comfyui import ComfyBackend
        be = ComfyBackend(st.s)
        try:
            return [be.check_workflow(n) for n in ("image_anime_sdxl", "video_wan22_i2v")]
        except Exception as e:
            raise HTTPException(503, str(e))

    # ---- proyectos ----
    @app.get("/api/projects")
    def projects():
        return st.store.projects()

    @app.post("/api/projects")
    def new_project(body: dict = Body(...)):
        if not (body.get("story") or "").strip():
            raise HTTPException(400, "falta la historia")
        return {"id": st.store.create_project(body.get("title") or "Sin título", body["story"], {k: body[k] for k in ("minutes", "language") if k in body})}

    @app.post("/api/projects/{pid}/generate")
    def generate(pid: str):
        p = P(pid)
        if p["status"] not in ("created", "error"):
            raise HTTPException(409, f"el proyecto ya está en estado '{p['status']}'")
        if not st.llm.configured and not st.store.bible(pid):
            raise HTTPException(400, "El director IA necesita ANTHROPIC_API_KEY en el entorno del servidor")
        st.pipe.start(pid)
        return {"ok": True}

    @app.get("/api/projects/{pid}")
    def project(pid: str):
        p = P(pid)
        shots = st.store.shots(pid)
        by_status: dict = {}
        for s in shots:
            by_status[s["status"]] = by_status.get(s["status"], 0) + 1
        stats = st.q.stats(pid)
        dept = {}
        names = {"image": "Imágenes", "video": "Vídeo", "tts": "Voces", "music": "Música", "sfx": "Efectos", "qc": "Control de calidad", "direct": "Dirección", "assemble": "Montaje", "final_qc": "Inspección final"}
        for k, v in stats.items():
            tot = sum(v.values())
            dept[names.get(k, k)] = {"total": tot, "done": v.get("done", 0), "running": v.get("running", 0), "failed": v.get("failed", 0) + v.get("blocked", 0), "pending": v.get("pending", 0)}
        movie = st.store.assets(pid, "movie", "final")
        return {**p, "shots_by_status": by_status, "departments": dept, "movie": bool(movie),
                "open_issues": len([i for i in st.store.issues(pid) if i["status"] != "fixed"])}

    @app.get("/api/projects/{pid}/bible")
    def bible(pid: str):
        P(pid); return st.store.bible(pid)

    @app.get("/api/projects/{pid}/shots")
    def shots(pid: str):
        P(pid); return st.store.shots(pid)

    @app.get("/api/projects/{pid}/assets")
    def assets(pid: str, kind: str | None = None):
        P(pid)
        out = st.store.assets(pid, kind)
        root = st.s.projects_dir.resolve()
        for a in out:
            a["url"] = "/files/" + str(Path(a["path"]).resolve().relative_to(root))
        return out

    @app.get("/api/projects/{pid}/issues")
    def issues(pid: str, status: str | None = None):
        """Sólo problemas: lo aprobado no aparece aquí."""
        P(pid); return st.store.issues(pid, status)

    @app.get("/api/projects/{pid}/events")
    def events(pid: str):
        P(pid); return st.store.events(pid)

    @app.get("/api/projects/{pid}/movie")
    def movie(pid: str):
        a = st.store.assets(pid, "movie", "final")
        if not a:
            raise HTTPException(404, "la película aún no existe")
        return FileResponse(a[-1]["path"], media_type="video/mp4", filename="pelicula.mp4")

    @app.get("/files/{path:path}")
    def files(path: str):
        root = st.s.projects_dir.resolve()
        f = (root / path).resolve()
        if root not in f.parents or not f.is_file():
            raise HTTPException(404)
        return FileResponse(f)

    # ---- cola ----
    @app.get("/api/jobs")
    def jobs(project_id: str | None = None, status: str | None = None, kind: str | None = None, limit: int = 200, offset: int = 0):
        return st.q.list(project_id, status, kind, limit, offset)

    @app.get("/api/jobs/stats")
    def jstats(project_id: str | None = None):
        return st.q.stats(project_id)

    @app.post("/api/jobs/batch")
    def batch(body: list[dict] = Body(...)):
        """Envío masivo: lista de trabajos (cualquier tamaño) en UNA transacción."""
        specs = []
        for j in body:
            specs.append(JobSpec(j["kind"], j.get("params", {}), j.get("project_id", ""), j.get("resource", "cpu"), j.get("priority", 50),
                                 j.get("deps", []), j.get("dep_idx", []), j.get("vram_mb", 0), j.get("model", ""), j.get("max_attempts", 3), j.get("salt", ""), j.get("label", "")))
        return {"ids": st.q.submit(specs)}

    @app.post("/api/jobs/{jid}/retry")
    def retry(jid: int):
        return {"retried": st.q.retry(job_id=jid)}

    @app.post("/api/projects/{pid}/retry-failed")
    def retry_failed(pid: str):
        n = st.q.retry(project_id=pid)
        for s in st.store.shots(pid):
            if s["status"] == "failed":
                st.store.update_shot(pid, s["id"], status="planned")
        st.store.set_status(pid, status="producing")
        return {"retried": n}

    @app.post("/api/jobs/{jid}/cancel")
    def cancel(jid: int):
        return {"cancelled": st.q.cancel(job_id=jid)}

    @app.post("/api/jobs/{jid}/priority")
    def prio(jid: int, priority: int):
        st.q.set_priority(jid, priority); return {"ok": True}

    return app
