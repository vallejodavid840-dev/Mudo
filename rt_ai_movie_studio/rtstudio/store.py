"""Acceso a proyecto: rutas de almacenamiento organizadas + tablas de dominio."""
from __future__ import annotations
import json, shutil, time, uuid
from pathlib import Path


class Store:
    def __init__(self, db, settings):
        self.db, self.s = db, settings

    # ---- rutas ----
    def pdir(self, pid: str) -> Path:
        p = self.s.projects_dir / pid
        for sub in ("characters", "locations", "keyframes", "video", "audio", "qc", "render", "logs"):
            (p / sub).mkdir(parents=True, exist_ok=True)
        return p

    # ---- proyectos ----
    def create_project(self, title, story, settings=None) -> str:
        pid = uuid.uuid4().hex[:10]
        now = time.time()
        self.pdir(pid)
        self.db.conn().execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?,?)",
                               (pid, title, story, "created", "", json.dumps(settings or {}), None, now, now))
        return pid

    def project(self, pid):
        r = self.db.one("SELECT * FROM projects WHERE id=?", (pid,))
        if not r:
            return None
        d = dict(r); d["settings"] = json.loads(d["settings"] or "{}")
        return d

    def projects(self):
        return [dict(r) for r in self.db.q("SELECT id,title,status,stage,created,updated,error FROM projects ORDER BY created DESC")]

    def set_status(self, pid, status=None, stage=None, error=None):
        sets, a = ["updated=?"], [time.time()]
        for col, v in (("status", status), ("stage", stage), ("error", error)):
            if v is not None:
                sets.append(f"{col}=?"); a.append(v)
        self.db.conn().execute(f"UPDATE projects SET {','.join(sets)} WHERE id=?", a + [pid])

    def event(self, pid, level, msg):
        self.db.conn().execute("INSERT INTO events(project_id,level,message,created) VALUES(?,?,?,?)", (pid, level, msg, time.time()))

    def events(self, pid, limit=100):
        return [dict(r) for r in self.db.q("SELECT level,message,created FROM events WHERE project_id=? ORDER BY id DESC LIMIT ?", (pid, limit))]

    # ---- biblia ----
    def save_bible(self, pid, bible: dict):
        (self.pdir(pid) / "bible.json").write_text(json.dumps(bible, ensure_ascii=False, indent=2))

    def bible(self, pid):
        p = self.pdir(pid) / "bible.json"
        return json.loads(p.read_text()) if p.exists() else None

    # ---- planos ----
    def save_shots(self, pid, shots: list[dict]):
        with self.db.tx() as c:
            for s in shots:
                c.execute("INSERT OR REPLACE INTO shots(project_id,shot_id,seq,ord,data,status) VALUES(?,?,?,?,?,'planned')",
                          (pid, s["id"], s["seq"], s["ord"], json.dumps(s, ensure_ascii=False)))

    def shots(self, pid):
        out = []
        for r in self.db.q("SELECT * FROM shots WHERE project_id=? ORDER BY seq,ord", (pid,)):
            d = json.loads(r["data"]); d.update(status=r["status"], repairs=r["repairs"], video_path=r["video_path"],
                                                qc=json.loads(r["qc"]) if r["qc"] else None)
            out.append(d)
        return out

    def shot(self, pid, sid):
        return next((s for s in self.shots(pid) if s["id"] == sid), None)

    def update_shot(self, pid, sid, **kw):
        sets, a = [], []
        for k, v in kw.items():
            sets.append(f"{k}=?"); a.append(json.dumps(v) if k == "qc" else v)
        self.db.conn().execute(f"UPDATE shots SET {','.join(sets)} WHERE project_id=? AND shot_id=?", a + [pid, sid])

    # ---- activos ----
    def add_asset(self, pid, kind, ref_id, path, meta=None):
        self.db.conn().execute("INSERT OR IGNORE INTO assets(project_id,kind,ref_id,path,meta,created) VALUES(?,?,?,?,?,?)",
                               (pid, kind, ref_id, str(path), json.dumps(meta or {}), time.time()))

    def assets(self, pid, kind=None, ref_id=None):
        q, a = "SELECT * FROM assets WHERE project_id=?", [pid]
        if kind: q += " AND kind=?"; a.append(kind)
        if ref_id: q += " AND ref_id=?"; a.append(ref_id)
        return [dict(r) | {"meta": json.loads(r["meta"] or "{}")} for r in self.db.q(q + " ORDER BY id", a)]

    # ---- incidencias (solo problemas) ----
    def add_issue(self, pid, shot_id, d: dict, action="", status="open"):
        self.db.conn().execute(
            "INSERT INTO issues(project_id,shot_id,level,code,severity,t_start,t_end,message,cause,action,status,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, shot_id, d.get("level"), d.get("code"), d.get("severity"), d.get("t_start"), d.get("t_end"),
             d.get("message"), d.get("cause"), action, status, time.time()))

    def issues(self, pid, status=None):
        q, a = "SELECT * FROM issues WHERE project_id=?", [pid]
        if status: q += " AND status=?"; a.append(status)
        return [dict(r) for r in self.db.q(q + " ORDER BY id DESC", a)]

    def resolve_issues(self, pid, shot_id):
        self.db.conn().execute("UPDATE issues SET status='fixed' WHERE project_id=? AND shot_id=? AND status IN ('open','needs_attention','retried')", (pid, shot_id))

    def approve(self, pid, shot_id, path):
        self.db.conn().execute("INSERT OR REPLACE INTO approvals VALUES(?,?,?,?)", (pid, shot_id, str(path), time.time()))
