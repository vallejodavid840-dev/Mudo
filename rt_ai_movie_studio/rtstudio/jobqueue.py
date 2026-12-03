"""Cola de trabajos persistente: envío masivo en una transacción, dependencias, prioridades,
deduplicación, reintentos con backoff, reanudación y control de VRAM por recurso."""
from __future__ import annotations
import hashlib, json, time
from dataclasses import dataclass, field

GPU, CPU = "gpu", "cpu"
TERMINAL = ("done", "failed", "cancelled")


@dataclass
class JobSpec:
    kind: str
    params: dict = field(default_factory=dict)
    project_id: str = ""
    resource: str = CPU
    priority: int = 50
    deps: list = field(default_factory=list)       # ids de trabajos ya existentes
    dep_idx: list = field(default_factory=list)    # índices (menores) dentro del mismo lote
    vram_mb: int = 0
    model: str = ""                                # familia de modelo (afinidad: evita recargas)
    max_attempts: int = 3
    salt: str = ""                                 # distingue reparaciones del original
    label: str = ""

    def key(self) -> str:
        blob = json.dumps([self.project_id, self.kind, self.params, self.salt], sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()


class JobQueue:
    def __init__(self, db):
        self.db = db

    # ---------------- envío ----------------
    def submit(self, specs: list[JobSpec]) -> list[int]:
        """Envía N trabajos en UNA transacción (sin límite artificial). Devuelve ids
        (reutiliza el id existente si el trabajo es un duplicado)."""
        ids: list[int] = []
        now = time.time()
        with self.db.tx() as c:
            for s in specs:
                key = s.key()
                row = c.execute("SELECT id FROM jobs WHERE dedupe_key=?", (key,)).fetchone()
                if row:
                    ids.append(row["id"])
                    continue
                cur = c.execute(
                    "INSERT INTO jobs(project_id,kind,resource,params,dedupe_key,priority,max_attempts,"
                    "vram_mb,model,label,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (s.project_id, s.kind, s.resource, json.dumps(s.params, default=str), key, s.priority,
                     s.max_attempts, s.vram_mb, s.model, s.label or s.kind, now))
                jid = cur.lastrowid
                ids.append(jid)
                deps = list(s.deps) + [ids[i] for i in s.dep_idx if 0 <= i < len(ids) - 1]
                for d in set(deps):
                    c.execute("INSERT OR IGNORE INTO job_deps VALUES(?,?)", (jid, d))
        return ids

    # ---------------- ejecución ----------------
    def _propagate(self, c):
        c.execute("""UPDATE jobs SET status='blocked', error='dependencia fallida o cancelada'
            WHERE status='pending' AND EXISTS(SELECT 1 FROM job_deps d JOIN jobs p ON p.id=d.dep_id
                WHERE d.job_id=jobs.id AND p.status IN ('failed','cancelled','blocked'))""")
        c.execute("""UPDATE jobs SET status='pending', error=NULL
            WHERE status='blocked' AND NOT EXISTS(SELECT 1 FROM job_deps d JOIN jobs p ON p.id=d.dep_id
                WHERE d.job_id=jobs.id AND p.status IN ('failed','cancelled','blocked'))""")

    def propagate(self):
        """Marca como 'blocked' (o desbloquea) los dependientes sin esperar al siguiente claim."""
        with self.db.tx() as c:
            self._propagate(c)

    def claim(self, resource: str, vram_free_mb: int = 10**9, loaded_model: str = "") -> dict | None:
        now = time.time()
        with self.db.tx() as c:
            self._propagate(c)
            row = c.execute("""SELECT * FROM jobs j WHERE status='pending' AND resource=? AND not_before<=?
                AND vram_mb<=? AND NOT EXISTS(SELECT 1 FROM job_deps d JOIN jobs p ON p.id=d.dep_id
                    WHERE d.job_id=j.id AND p.status!='done')
                ORDER BY priority DESC, (model=?) DESC, id ASC LIMIT 1""",
                            (resource, now, vram_free_mb, loaded_model)).fetchone()
            if not row:
                return None
            c.execute("UPDATE jobs SET status='running', attempts=attempts+1, started=?, heartbeat=? WHERE id=?",
                      (now, now, row["id"]))
            d = dict(row)
            d["params"] = json.loads(d["params"])
            d["attempts"] += 1
            return d

    def heartbeat(self, job_id):
        self.db.conn().execute("UPDATE jobs SET heartbeat=? WHERE id=?", (time.time(), job_id))

    def complete(self, job_id, result: dict | None):
        with self.db.tx() as c:
            c.execute("UPDATE jobs SET status='done', result=?, error=NULL, finished=? WHERE id=?",
                      (json.dumps(result or {}, default=str), time.time(), job_id))

    def fail(self, job_id, error: str, retryable=True, backoff_s=5.0):
        """Reintenta con backoff exponencial hasta max_attempts; después queda 'failed'."""
        with self.db.tx() as c:
            r = c.execute("SELECT attempts,max_attempts FROM jobs WHERE id=?", (job_id,)).fetchone()
            if retryable and r["attempts"] < r["max_attempts"]:
                c.execute("UPDATE jobs SET status='pending', error=?, not_before=? WHERE id=?",
                          (error[-2000:], time.time() + backoff_s * 2 ** (r["attempts"] - 1), job_id))
                return "retry"
            c.execute("UPDATE jobs SET status='failed', error=?, finished=? WHERE id=?",
                      (error[-2000:], time.time(), job_id))
            return "failed"

    def recover_stale(self, older_than_s: float | None = None) -> int:
        """Tras una interrupción, los 'running' vuelven a 'pending' (reanudación)."""
        with self.db.tx() as c:
            cond, args = "status='running'", ()
            if older_than_s is not None:
                cond += " AND heartbeat<?"
                args = (time.time() - older_than_s,)
            return c.execute(f"UPDATE jobs SET status='pending', error='reanudado tras interrupción' WHERE {cond}", args).rowcount

    # ---------------- control ----------------
    def retry(self, job_id=None, project_id=None, only_failed=True):
        with self.db.tx() as c:
            q = "UPDATE jobs SET status='pending', attempts=0, error=NULL, not_before=0 WHERE status IN ('failed','blocked','cancelled')"
            a = []
            if job_id:
                q += " AND id=?"; a.append(job_id)
            if project_id:
                q += " AND project_id=?"; a.append(project_id)
            return c.execute(q, a).rowcount

    def cancel(self, job_id=None, project_id=None):
        with self.db.tx() as c:
            q = "UPDATE jobs SET status='cancelled', finished=? WHERE status IN ('pending','blocked')"
            a: list = [time.time()]
            if job_id:
                q += " AND id=?"; a.append(job_id)
            if project_id:
                q += " AND project_id=?"; a.append(project_id)
            return c.execute(q, a).rowcount

    def set_priority(self, job_id, priority):
        self.db.conn().execute("UPDATE jobs SET priority=? WHERE id=?", (priority, job_id))

    def get(self, job_id):
        r = self.db.one("SELECT * FROM jobs WHERE id=?", (job_id,))
        return dict(r) if r else None

    def list(self, project_id=None, status=None, kind=None, limit=200, offset=0):
        q, a = "SELECT id,project_id,kind,resource,priority,status,attempts,max_attempts,model,label,error,created,started,finished FROM jobs WHERE 1=1", []
        for col, v in (("project_id", project_id), ("status", status), ("kind", kind)):
            if v:
                q += f" AND {col}=?"; a.append(v)
        q += " ORDER BY id DESC LIMIT ? OFFSET ?"
        return [dict(r) for r in self.db.q(q, a + [limit, offset])]

    def stats(self, project_id=None) -> dict:
        q, a = "SELECT kind,status,COUNT(*) n FROM jobs", ()
        if project_id:
            q += " WHERE project_id=?"; a = (project_id,)
        out: dict = {}
        for r in self.db.q(q + " GROUP BY kind,status", a):
            out.setdefault(r["kind"], {})[r["status"]] = r["n"]
        return out

    def running_vram(self) -> int:
        return self.db.one("SELECT COALESCE(SUM(vram_mb),0) v FROM jobs WHERE status='running' AND resource='gpu'")["v"]

    def open_count(self, project_id, exclude_kinds=()) -> int:
        q = "SELECT COUNT(*) n FROM jobs WHERE project_id=? AND status IN ('pending','running')"
        a = [project_id]
        for k in exclude_kinds:
            q += " AND kind!=?"; a.append(k)
        return self.db.one(q, a)["n"]
