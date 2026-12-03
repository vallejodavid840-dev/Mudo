"""Pool de trabajadores: hilos por recurso (gpu/cpu). La UI nunca espera a la generación."""
from __future__ import annotations
import logging, subprocess, threading, time, traceback

log = logging.getLogger("rt.workers")


class PermanentError(Exception):
    """Error no reintentable (parámetros inválidos, modelo ausente...)."""


def gpu_free_mb() -> int | None:
    """VRAM libre real vía nvidia-smi; None si no hay GPU visible (p.ej. este contenedor)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5)
        return int(out.stdout.strip().splitlines()[0]) if out.returncode == 0 else None
    except Exception:
        return None


class WorkerPool:
    def __init__(self, queue, handlers: dict, settings, on_event=None):
        self.q, self.handlers, self.s = queue, handlers, settings
        self.on_event = on_event or (lambda job, status: None)
        self._stop = threading.Event()
        self.threads: list[threading.Thread] = []
        self.loaded_model = ""
        self._lock = threading.Lock()
        self._paused = False

    @property
    def paused(self):
        return self._paused

    @paused.setter
    def paused(self, v):
        with self._lock:          # espera a cualquier claim en curso: tras volver, nadie reclama trabajos
            self._paused = bool(v)

    def start(self):
        self.q.recover_stale()
        for res, n in (("gpu", self.s.gpu_slots), ("cpu", self.s.cpu_slots)):
            for i in range(n):
                t = threading.Thread(target=self._loop, args=(res,), name=f"{res}-{i}", daemon=True)
                t.start(); self.threads.append(t)

    def stop(self, timeout=10):
        self._stop.set()
        for t in self.threads:
            t.join(timeout)

    def _vram_free(self) -> int:
        budget_free = self.s.vram_budget_mb - self.q.running_vram()
        real = gpu_free_mb()
        return max(0, min(budget_free, real) if real is not None else budget_free)

    def _loop(self, res):
        while not self._stop.is_set():
            job = None
            try:
                with self._lock:  # serializa claims (VRAM) y los hace atómicos respecto a la pausa
                    if not self._paused:
                        job = self.q.claim(res, self._vram_free() if res == "gpu" else 10**9, self.loaded_model)
            except Exception:
                log.exception("claim falló")
            if not job:
                self._stop.wait(0.3)
                continue
            self._run(job)

    def _run(self, job):
        h = self.handlers.get(job["kind"])
        try:
            if h is None:
                raise PermanentError(f"sin handler para '{job['kind']}'")
            if job["model"]:
                self.loaded_model = job["model"]
            result = h(job)
            self.q.complete(job["id"], result)
            self.on_event(job, "done")
        except PermanentError as e:
            self.q.fail(job["id"], str(e), retryable=False)
            self.on_event(job, "failed")
        except Exception as e:
            log.warning("job %s falló: %s", job["id"], e)
            st = self.q.fail(job["id"], f"{e}\n{traceback.format_exc()[-800:]}", True, self.s.retry_backoff_s)
            self.on_event(job, "failed" if st == "failed" else "retry")
