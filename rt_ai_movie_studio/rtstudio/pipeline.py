"""Orquestador de producción: un clic -> dirección -> planificación masiva -> generación -> QC/reparación -> montaje."""
from __future__ import annotations
import hashlib, json, logging, math, shutil, subprocess, threading
from pathlib import Path
from .adapters import get_backend, BackendError
from .assembly import render_shot, join_sequence, concat_segments, missing_card
from .director import Director
from .jobqueue import JobQueue, JobSpec, GPU, CPU
from .prompts import character_prompts, location_prompt, keyframe_prompt, video_prompt, tts_prompt
from .qc import QCRunner
from .qc.types import SEV
from .registry import vram_for, family_for
from .repair import plan_repair
from .schemas import Bible, Shot
from .workers import PermanentError

log = logging.getLogger("rt.pipeline")
TERMINAL_SHOT = ("approved", "needs_attention", "failed")


def seed_for(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


class Pipeline:
    def __init__(self, settings, db, store, queue: JobQueue, llm):
        self.s, self.db, self.store, self.q, self.llm = settings, db, store, queue, llm
        self.qc = QCRunner(settings, llm)
        self.director = Director(llm, settings)
        self._adv = threading.Lock()

    def handlers(self):
        return {"direct": self.h_direct, "image": self.h_image, "video": self.h_video, "tts": self.h_audio,
                "music": self.h_audio, "sfx": self.h_audio, "qc": self.h_qc, "assemble": self.h_assemble,
                "final_qc": self.h_final_qc}

    def _res(self, kind):
        """GPU si el backend usa la GPU (ComfyUI/sintético de imagen y vídeo); audio por comando = CPU."""
        be = self.s.backends.get(kind)
        if kind in ("image", "video"):
            return GPU if be in ("comfyui", "synthetic") else CPU
        return GPU if be == "comfyui" else CPU

    # ------------------------------------------------------------------ inicio (un clic)
    def start(self, pid: str):
        self.store.set_status(pid, "directing", "queued", "")
        self.q.submit([JobSpec("direct", {"project_id": pid}, pid, CPU, 100, max_attempts=2, label="direct")])

    # ------------------------------------------------------------------ dirección
    def h_direct(self, job):
        pid = job["project_id"]
        p = self.store.project(pid)
        try:
            self.store.set_status(pid, stage="biblia de continuidad")
            if not self.store.bible(pid):
                bible = self.director.build_bible(p["story"], p["settings"].get("minutes", 10), p["settings"].get("language", "es"))
                self.store.save_bible(pid, bible.model_dump())
            else:
                bible = Bible.model_validate(self.store.bible(pid))
            if not self.store.shots(pid):
                screenplay, allshots = [], []
                for sq in bible.sequences:
                    self.store.set_status(pid, stage=f"guion y planos: secuencia {sq.id}/{len(bible.sequences)}")
                    text, shots = self.director.plan_sequence(bible, sq)
                    screenplay.append(f"## Secuencia {sq.id}: {sq.title}\n\n{text}\n")
                    allshots += [s.model_dump() for s in shots]
                (self.store.pdir(pid) / "screenplay.md").write_text("\n".join(screenplay))
                self.store.save_shots(pid, allshots)
        except Exception as e:
            self.store.set_status(pid, "error", "dirección", f"{e}")
            raise PermanentError(f"dirección falló: {e}")
        n = self.plan_production(pid)
        self.store.set_status(pid, "producing", f"{n} trabajos enviados")
        return {"jobs": n}

    # ------------------------------------------------------------------ planificación masiva
    def plan_production(self, pid: str) -> int:
        """Convierte la biblia + planos en TODOS los trabajos, enviados en una sola operación."""
        b = Bible.model_validate(self.store.bible(pid))
        shots = [Shot.model_validate({k: v for k, v in s.items() if k in Shot.model_fields}) for s in self.store.shots(pid)]
        S = self.s
        specs: list[JobSpec] = []
        char_idx: dict[str, int] = {}
        loc_idx: dict[str, int] = {}

        def add(spec): specs.append(spec); return len(specs) - 1

        for c in b.characters:
            for i, pr in enumerate(character_prompts(b, c)):
                idx = add(JobSpec("image", {**pr, "out_kind": "character", "ref_id": c.id, "seed": seed_for(pid, c.id, pr["variant"]),
                                            "width": 1024, "height": 1024}, pid, self._res("image"), 90 if i == 0 else 60,
                                  vram_mb=vram_for("image"), model=family_for("image"), label=f"char:{c.id}:{pr['variant']}"))
                if i == 0:
                    char_idx[c.id] = idx
        for l in b.locations:
            pr = location_prompt(b, l)
            loc_idx[l.id] = add(JobSpec("image", {**pr, "out_kind": "location", "ref_id": l.id, "seed": seed_for(pid, l.id),
                                                  "width": S.width, "height": S.height}, pid, self._res("image"), 85,
                                        vram_mb=vram_for("image"), model=family_for("image"), label=f"loc:{l.id}"))
        for sh in shots:
            kp = keyframe_prompt(b, sh)
            deps = [char_idx[c] for c in sh.characters if c in char_idx] + ([loc_idx[sh.location]] if sh.location in loc_idx else [])
            ki = add(JobSpec("image", {**kp, "out_kind": "keyframe", "ref_id": sh.id, "shot_id": sh.id, "seed": seed_for(pid, sh.id, "kf"),
                                       "width": S.keyframe_w, "height": S.keyframe_h}, pid, self._res("image"), 70, dep_idx=deps,
                             vram_mb=vram_for("image"), model=family_for("image"), label=f"keyframe:{sh.id}"))
            vi = add(JobSpec("video", {"shot_id": sh.id, "attempt": 0, "seconds": sh.duration}, pid, self._res("video"), 60, dep_idx=[ki],
                             vram_mb=vram_for("video"), model=family_for("video"), label=f"video:{sh.id}"))
            add(JobSpec("qc", {"shot_id": sh.id, "attempt": 0}, pid, CPU, 80, dep_idx=[vi], label=f"qc:{sh.id}"))
            for n, d in enumerate(sh.dialogue):
                add(JobSpec("tts", {**tts_prompt(b, d.character, d.line), "shot_id": sh.id, "idx": n, "start": d.start, "kind": "tts",
                                    "seed": seed_for(pid, sh.id, n)}, pid, self._res("tts"), 40, vram_mb=vram_for("tts"),
                            model=family_for("tts"), label=f"tts:{sh.id}"))
            for n, fx in enumerate(sh.sfx):
                add(JobSpec("sfx", {"prompt": fx, "duration": min(sh.duration, 4), "shot_id": sh.id, "idx": n, "start": 0.0, "kind": "sfx", "seed": seed_for(pid, sh.id, "sfx", n)},
                            pid, self._res("sfx"), 30, vram_mb=vram_for("sfx"), model=family_for("sfx"), label=f"sfx:{sh.id}"))
        for sq in b.sequences:
            dur = sum(s.duration for s in shots if s.seq == sq.id)
            add(JobSpec("music", {"prompt": f"{sq.music_mood or b.tone}, anime film score, instrumental", "duration": max(10, dur),
                                  "seq": sq.id, "kind": "music", "seed": seed_for(pid, "music", sq.id)}, pid, self._res("music"), 30, vram_mb=vram_for("music"),
                        model=family_for("music"), label=f"music:seq{sq.id}"))
        ids = self.q.submit(specs)
        return len(ids)

    # ------------------------------------------------------------------ generación
    def _out(self, pid, sub):
        return self.store.pdir(pid) / sub

    def h_image(self, job):
        pid, p = job["project_id"], dict(job["params"])
        kind = p.get("out_kind")
        if kind == "keyframe":
            sh = self.store.shot(pid, p["shot_id"])
            refs = [a for c in (sh["characters"] if sh else [])[:1] for a in self.store.assets(pid, "character", c) if a["meta"].get("variant") == "sheet"]
            if refs and self.s.backends.get("image") != "synthetic":
                p["ref_image"] = refs[0]["path"]
        be = get_backend(self.s, "image")
        sub = {"character": "characters", "location": "locations", "keyframe": "keyframes"}[kind]
        try:
            files = be.run("image", p, self._out(pid, sub))
        except BackendError as e:
            raise PermanentError(str(e)) if "plantilla" in str(e) or "rechazado" in str(e) else e
        self.store.add_asset(pid, kind, p["ref_id"], files[0], {"variant": p.get("variant", ""), "seed": p.get("seed"), "job": job["id"], "prompt": p.get("prompt", "")})
        return {"path": str(files[0])}

    def _latest(self, pid, kind, ref):
        a = self.store.assets(pid, kind, ref)
        return a[-1] if a else None

    def h_video(self, job):
        pid, p = job["project_id"], job["params"]
        sid, attempt = p["shot_id"], int(p.get("attempt", 0))
        sh = self.store.shot(pid, sid)
        b = Bible.model_validate(self.store.bible(pid))
        key = self._latest(pid, "keyframe", sid)
        if not key:
            raise PermanentError(f"sin fotograma clave para {sid}")
        shot = Shot.model_validate({k: v for k, v in sh.items() if k in Shot.model_fields})
        vp = video_prompt(b, shot, int(p.get("strengthen", 0)))
        seconds = float(p.get("seconds", shot.duration))
        native = self.s.native_fps
        params = {**vp, "negative": vp["negative"] + p.get("extra_negative", ""), "init_image": key["path"],
                  "seed": seed_for(pid, sid, "video", attempt), "seconds": seconds, "length": int(round(seconds * native / 4)) * 4 + 1,
                  "video_fps": native, "motion": 0.6 if p.get("reduce_motion") else 1.0, "width": self.s.width, "height": self.s.height}
        be = get_backend(self.s, "video")
        vdir = self._out(pid, "video")
        n = max(1, math.ceil(seconds / self.s.max_clip_seconds - 1e-6))
        clips, init = [], key["path"]
        for i in range(n):           # planos largos: clip i+1 arranca del último fotograma del clip i
            cp = {**params, "init_image": init, "seconds": seconds / n, "length": int(round(seconds / n * native / 4)) * 4 + 1,
                  "seed": seed_for(pid, sid, "video", attempt, i)}
            f = be.run("video", cp, vdir)[0]
            clips.append(f)
            if i < n - 1:
                init = str(vdir / f"{sid}_a{attempt}_c{i}_last.png")
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.2", "-i", str(f), "-update", "1", "-frames:v", "1", init], check=True)
        dst = vdir / f"{sid}_a{attempt}{clips[0].suffix}"
        if n == 1:
            shutil.move(clips[0], dst)
        else:
            lst = vdir / f"{sid}_a{attempt}_clips.txt"
            lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset", "veryfast",
                                "-crf", "16", "-pix_fmt", "yuv420p", str(dst)], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(f"unión de clips falló: {r.stderr[-300:]}")
        self.store.add_asset(pid, "video", sid, dst, {"attempt": attempt, "params": {k: v for k, v in params.items() if k != "init_image"}})
        self.store.update_shot(pid, sid, status="generated", video_path=str(dst))
        return {"path": str(dst)}

    def h_audio(self, job):
        pid, p = job["project_id"], job["params"]
        kind = job["kind"]
        files = get_backend(self.s, kind).run(kind, p, self._out(pid, "audio"))
        ref = p.get("shot_id") or f"seq{p.get('seq')}"
        self.store.add_asset(pid, kind, ref, files[0], {"idx": p.get("idx", 0), "start": p.get("start", 0.0), "job": job["id"],
                                                        "speaker": p.get("speaker"), "text": p.get("text"), "gain_db": p.get("gain_db", 0)})
        return {"path": str(files[0])}

    # ------------------------------------------------------------------ control de calidad + reparación
    def _shot_audio(self, pid, sid):
        """Último audio generado por (kind, idx)."""
        best = {}
        for a in self.store.assets(pid, "tts", sid) + self.store.assets(pid, "sfx", sid):
            best[(a["kind"], a["meta"].get("idx", 0))] = a
        return [{"path": a["path"], "kind": a["kind"], "start": a["meta"].get("start", 0.0), "gain_db": a["meta"].get("gain_db", 0)} for a in best.values()]

    def h_qc(self, job):
        pid, p = job["project_id"], job["params"]
        sid = p["shot_id"]
        sh = self.store.shot(pid, sid)
        video = Path(sh["video_path"]) if sh.get("video_path") else None
        if not video:
            raise PermanentError("plano sin vídeo")
        key = self._latest(pid, "keyframe", sid)
        refs = [Path(a["path"]) for c in sh["characters"] for a in self.store.assets(pid, "character", c) if a["meta"].get("variant") == "sheet"]
        prev = prev_ok = None
        allshots = self.store.shots(pid)
        i = next(i for i, s in enumerate(allshots) if s["id"] == sid)
        if i > 0 and allshots[i - 1].get("video_path") and allshots[i - 1]["location"] == sh["location"]:
            prev, prev_ok = Path(allshots[i - 1]["video_path"]), True
        rep = self.qc.inspect_shot(video, sh, Path(key["path"]) if key else None, refs, self._shot_audio(pid, sid), prev, bool(prev_ok))
        rd = rep.to_dict()
        n = int(sh["repairs"])
        (self._out(pid, "qc") / f"{sid}_r{n}.json").write_text(json.dumps(rd, ensure_ascii=False, indent=2))
        score = sum(SEV[d.severity] for d in rep.defects)
        prev_qc = sh.get("qc") or {}
        cands = prev_qc.get("candidates", []) + [{"path": str(video), "score": score, "repair": n}]
        if rep.approved:
            self.store.approve(pid, sid, video)
            self.store.resolve_issues(pid, sid)
            self.store.update_shot(pid, sid, status="approved", qc={**rd, "candidates": cands})
        else:
            serious = [d for d in rd["defects"] if d["severity"] in ("major", "critical")] or rd["defects"]
            if n < self.s.max_repairs_per_shot:
                plans = plan_repair(serious, n + 1)
                for d in serious:
                    self.store.add_issue(pid, sid, d, action=f"reparación {n + 1}: " + ", ".join(pl.target for pl in plans), status="open")
                self.store.update_shot(pid, sid, status="repairing", repairs=n + 1, qc={**rd, "candidates": cands})
                self._submit_repair(pid, sid, n + 1, plans)
            else:
                best = min(cands, key=lambda c: c["score"])
                self.db.conn().execute("UPDATE issues SET status='retried' WHERE project_id=? AND shot_id=? AND status='open'", (pid, sid))
                for d in serious:
                    self.store.add_issue(pid, sid, d, action="reintentos agotados", status="needs_attention")
                self.store.update_shot(pid, sid, status="needs_attention", video_path=best["path"], qc={**rd, "candidates": cands})
        self.advance(pid)
        return {"approved": rep.approved, "defects": len(rep.defects)}

    def _submit_repair(self, pid, sid, attempt, plans):
        S = self.s
        specs, dep_idx = [], []
        for pl in plans:
            if pl.target == "audio":
                for a in self.store.assets(pid, "tts", sid):
                    p = dict(self.q.get(a["meta"]["job"])["params"] if a["meta"].get("job") else {})
                    if not p: continue
                    p.update(seed=seed_for(pid, sid, "tts", attempt), speed=1.15 if "dialogue_overruns_shot" in pl.causes else 1.0,
                             gain_db=-6 if "audio_clipping" in pl.causes else 0, repair=attempt)
                    specs.append(JobSpec("tts", p, pid, self._res("tts"), 95, salt=f"r{attempt}", label=f"tts:{sid}", vram_mb=vram_for("tts"), model=family_for("tts")))
            else:
                base_ki = None
                if pl.regen_keyframe:
                    kp = self.q.db.one("SELECT params FROM jobs WHERE project_id=? AND label=?", (pid, f"keyframe:{sid}"))
                    kparams = json.loads(kp["params"]); kparams["seed"] = seed_for(pid, sid, "kf", attempt)
                    specs.append(JobSpec("image", kparams, pid, self._res("image"), 96, salt=f"r{attempt}", label=f"keyframe:{sid}",
                                         vram_mb=vram_for("image"), model=family_for("image")))
                    base_ki = len(specs) - 1
                specs.append(JobSpec("video", {"shot_id": sid, "attempt": attempt, "strengthen": pl.strengthen, "extra_negative": pl.extra_negative,
                                               "reduce_motion": pl.reduce_motion, "seconds": max(2.0, (self.store.shot(pid, sid)["duration"]) * (0.7 if pl.shorten else 1.0))},
                                     pid, self._res("video"), 97, dep_idx=[base_ki] if base_ki is not None else [], salt=f"r{attempt}",
                                     label=f"video:{sid}", vram_mb=vram_for("video"), model=family_for("video")))
                dep_idx.append(len(specs) - 1)
        specs.append(JobSpec("qc", {"shot_id": sid, "attempt": attempt}, pid, CPU, 98, dep_idx=list(range(len(specs))), salt=f"r{attempt}", label=f"qc:{sid}"))
        self.q.submit(specs)

    # ------------------------------------------------------------------ avance del proyecto
    def advance(self, pid):
        with self._adv:
            self.q.propagate()
            p = self.store.project(pid)
            if not p or p["status"] != "producing":
                return
            for s in self.store.shots(pid):
                if s["status"] in TERMINAL_SHOT:
                    continue
                open_n = self.db.one("SELECT COUNT(*) n FROM jobs WHERE project_id=? AND label LIKE ? AND status IN ('pending','running')", (pid, f"%:{s['id']}"))["n"]
                if open_n == 0:
                    err = self.db.one("SELECT label,error FROM jobs WHERE project_id=? AND label LIKE ? AND status IN ('failed','blocked') ORDER BY id DESC LIMIT 1", (pid, f"%:{s['id']}"))
                    self.store.update_shot(pid, s["id"], status="failed")
                    self.store.add_issue(pid, s["id"], {"level": "pipeline", "code": "generation_failed", "severity": "critical",
                                                        "message": f"el trabajo {err['label'] if err else '?'} falló tras los reintentos: {(err['error'] if err else '')[:200]}",
                                                        "cause": "ver registro de errores del trabajo"}, action="requiere intervención", status="needs_attention")
            shots = self.store.shots(pid)
            if shots and all(s["status"] in TERMINAL_SHOT for s in shots):
                if self.q.open_count(pid, exclude_kinds=("assemble", "final_qc")) == 0:
                    self.store.set_status(pid, stage="montaje")
                    # salt = nº de montajes previos: tras reintentar planos se vuelve a montar (sin él, la deduplicación lo impediría)
                    run = self.db.one("SELECT COUNT(*) n FROM jobs WHERE project_id=? AND kind='assemble'", (pid,))["n"]
                    self.q.submit([JobSpec("assemble", {"run": run}, pid, CPU, 99, label="assemble", max_attempts=2, salt=f"run{run}")])
                    self.store.set_status(pid, status="assembling")

    # ------------------------------------------------------------------ montaje + QC final
    def h_assemble(self, job):
        pid = job["project_id"]
        b = Bible.model_validate(self.store.bible(pid))
        S = self.s
        shots = self.store.shots(pid)
        rdir = self._out(pid, "render")
        (rdir / "shots").mkdir(exist_ok=True); (rdir / "seq").mkdir(exist_ok=True)
        segs, missing = [], []
        for sq in b.sequences:
            files, trans = [], []
            for s in [x for x in shots if x["seq"] == sq.id]:
                out = rdir / "shots" / f"{s['id']}.mp4"
                if s.get("video_path") and Path(s["video_path"]).exists():
                    render_shot(Path(s["video_path"]), self._shot_audio(pid, s["id"]), out, S.width, S.height, S.fps)
                else:
                    missing.append(s["id"]); missing_card(out, s["duration"], S.width, S.height, S.fps, s["id"])
                files.append(out); trans.append(s.get("transition_out", "cut"))
            if not files:
                continue
            music = self.store.assets(pid, "music", f"seq{sq.id}")
            seg = rdir / "seq" / f"seq{sq.id:02d}.mp4"
            join_sequence(files, trans[:-1], seg, Path(music[-1]["path"]) if music else None)
            segs.append(seg)
        movie = rdir / "movie.mp4"
        concat_segments(segs, movie)
        self.store.add_asset(pid, "movie", "final", movie)
        self.store.set_status(pid, status="qc_final", stage="inspección final")
        self.q.submit([JobSpec("final_qc", {"run": job["params"].get("run", 0)}, pid, CPU, 99, label="final_qc", salt=f"run{job['params'].get('run', 0)}")])
        return {"movie": str(movie), "missing": missing}

    def h_final_qc(self, job):
        pid = job["project_id"]
        movie = Path(self.store.assets(pid, "movie", "final")[-1]["path"])
        shots = self.store.shots(pid)
        rep = self.qc.inspect_final(movie, sum(s["duration"] for s in shots), [s["duration"] for s in shots])
        (self._out(pid, "qc") / "final.json").write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        self.store.resolve_issues(pid, "FINAL")      # el montaje anterior queda superado por esta inspección
        for d in rep.defects:
            self.store.add_issue(pid, "FINAL", d.to_dict(), action="revisar película", status="needs_attention" if d.severity != "minor" else "open")
        pending = [i for i in self.store.issues(pid) if i["status"] == "needs_attention"]
        self.store.set_status(pid, status="done" if not pending else "done_with_issues", stage="terminado")
        return {"approved": rep.approved, "needs_attention": len(pending)}

    def on_event(self, job, status):
        if job["kind"] in ("assemble", "final_qc", "direct") and status == "failed":
            self.store.set_status(job["project_id"], "error", "montaje/dirección", f"{job['kind']} falló tras los reintentos (ver cola de trabajos)")
        if job["project_id"] and job["kind"] not in ("assemble", "final_qc") and status in ("done", "failed"):
            try:
                self.advance(job["project_id"])
            except Exception:
                log.exception("advance falló")
