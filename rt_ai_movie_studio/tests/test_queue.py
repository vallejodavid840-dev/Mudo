import time
from rtstudio.db import DB
from rtstudio.jobqueue import JobQueue, JobSpec


def mk(tmp_path):
    return JobQueue(DB(tmp_path / "q.db"))


def test_bulk_submit_1500_in_one_call_no_artificial_limit(tmp_path):
    q = mk(tmp_path)
    t = time.time()
    ids = q.submit([JobSpec("image", {"i": i}, "p") for i in range(1500)])
    assert len(set(ids)) == 1500 and time.time() - t < 10
    assert q.stats("p")["image"]["pending"] == 1500


def test_dedupe_returns_same_id(tmp_path):
    q = mk(tmp_path)
    a = q.submit([JobSpec("image", {"x": 1}, "p")])[0]
    b = q.submit([JobSpec("image", {"x": 1}, "p"), JobSpec("image", {"x": 1}, "p", salt="repair1")])
    assert b[0] == a and b[1] != a


def test_priority_and_dependencies(tmp_path):
    q = mk(tmp_path)
    ids = q.submit([JobSpec("a", {"n": 0}, "p", priority=10), JobSpec("b", {"n": 1}, "p", priority=99, dep_idx=[0]),
                    JobSpec("c", {"n": 2}, "p", priority=50)])
    j = q.claim("cpu")
    assert j["kind"] == "c"          # b tiene prioridad alta pero depende de a (que aún no está 'done')
    q.complete(j["id"], {})
    j = q.claim("cpu"); assert j["kind"] == "a"
    assert q.claim("cpu") is None    # b sigue esperando a que 'a' termine
    q.complete(j["id"], {})
    assert q.claim("cpu")["kind"] == "b"


def test_retry_backoff_then_failed_then_blocked_and_unblock(tmp_path):
    q = mk(tmp_path)
    a, b = q.submit([JobSpec("a", {}, "p", max_attempts=2), JobSpec("b", {"z": 1}, "p", dep_idx=[0])])
    j = q.claim("cpu")
    assert q.fail(j["id"], "boom", True, backoff_s=0.0) == "retry"
    j = q.claim("cpu"); assert j["attempts"] == 2
    assert q.fail(j["id"], "boom", True, 0.0) == "failed"
    assert q.claim("cpu") is None
    assert q.get(b)["status"] == "blocked"
    q.retry(job_id=a)
    j = q.claim("cpu"); assert j["id"] == a
    q.complete(a, {})
    assert q.claim("cpu")["id"] == b          # desbloqueado


def test_backoff_delays_job(tmp_path):
    q = mk(tmp_path)
    q.submit([JobSpec("a", {}, "p")])
    j = q.claim("cpu"); q.fail(j["id"], "x", True, backoff_s=60)
    assert q.claim("cpu") is None


def test_resume_after_interruption(tmp_path):
    q = mk(tmp_path)
    q.submit([JobSpec("a", {}, "p")])
    j = q.claim("cpu")
    q2 = mk(tmp_path)                          # "reinicio" del proceso
    assert q2.recover_stale() == 1
    assert q2.claim("cpu")["id"] == j["id"]


def test_vram_gate_and_model_affinity(tmp_path):
    q = mk(tmp_path)
    q.submit([JobSpec("video", {"i": 1}, "p", "gpu", vram_mb=30000, model="wan"),
              JobSpec("image", {"i": 2}, "p", "gpu", vram_mb=9000, model="sdxl"),
              JobSpec("image", {"i": 3}, "p", "gpu", vram_mb=9000, model="sdxl")])
    assert q.claim("gpu", vram_free_mb=20000)["kind"] == "image"       # el vídeo no cabe
    assert q.claim("gpu", vram_free_mb=45000, loaded_model="sdxl")["params"]["i"] == 3   # afinidad con el modelo cargado
    assert q.claim("gpu", vram_free_mb=45000)["kind"] == "video"


def test_cancel_and_concurrent_claims_unique(tmp_path):
    import threading
    q = mk(tmp_path)
    q.submit([JobSpec("a", {"i": i}, "p") for i in range(200)])
    got, lock = [], threading.Lock()
    def w():
        while (j := q.claim("cpu")):
            with lock: got.append(j["id"])
    ts = [threading.Thread(target=w) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(got) == 200 and len(set(got)) == 200
