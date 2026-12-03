"""SQLite (WAL) con conexión por hilo. Persistente: sobrevive a reinicios."""
from __future__ import annotations
import sqlite3, threading
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, title TEXT, story TEXT, status TEXT, stage TEXT,
  settings TEXT, error TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, kind TEXT, resource TEXT,
  params TEXT, dedupe_key TEXT UNIQUE, priority INTEGER DEFAULT 50, status TEXT DEFAULT 'pending',
  attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3, vram_mb INTEGER DEFAULT 0,
  model TEXT, not_before REAL DEFAULT 0, result TEXT, error TEXT, label TEXT,
  created REAL, started REAL, finished REAL, heartbeat REAL);
CREATE INDEX IF NOT EXISTS ix_jobs_claim ON jobs(status, resource, priority);
CREATE INDEX IF NOT EXISTS ix_jobs_proj ON jobs(project_id, status);
CREATE TABLE IF NOT EXISTS job_deps(job_id INTEGER, dep_id INTEGER, PRIMARY KEY(job_id, dep_id));
CREATE INDEX IF NOT EXISTS ix_deps_dep ON job_deps(dep_id);
CREATE TABLE IF NOT EXISTS shots(
  project_id TEXT, shot_id TEXT, seq INTEGER, ord INTEGER, data TEXT, status TEXT DEFAULT 'planned',
  repairs INTEGER DEFAULT 0, video_path TEXT, qc TEXT, PRIMARY KEY(project_id, shot_id));
CREATE TABLE IF NOT EXISTS assets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, kind TEXT, ref_id TEXT, path TEXT,
  meta TEXT, created REAL, UNIQUE(project_id, kind, ref_id, path));
CREATE TABLE IF NOT EXISTS issues(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, shot_id TEXT, level TEXT, code TEXT,
  severity TEXT, t_start REAL, t_end REAL, message TEXT, cause TEXT, action TEXT,
  status TEXT DEFAULT 'open', created REAL);
CREATE INDEX IF NOT EXISTS ix_issues_proj ON issues(project_id, status);
CREATE TABLE IF NOT EXISTS approvals(
  project_id TEXT, shot_id TEXT, path TEXT, created REAL, PRIMARY KEY(project_id, shot_id));
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, level TEXT, message TEXT, created REAL);
"""


class DB:
    def __init__(self, path):
        self.path = str(path)
        self._local = threading.local()
        self.conn().executescript(SCHEMA)

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA busy_timeout=30000")
            self._local.c = c
        return c

    @contextmanager
    def tx(self):
        c = self.conn()
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise

    def q(self, sql, args=()):
        return self.conn().execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.conn().execute(sql, args).fetchone()
