"""API real sobre uvicorn (sin httpx): proyectos, envío masivo, informes sólo-problemas, seguridad de /files."""
import json, threading, time, urllib.request, urllib.error
import pytest, uvicorn
from rtstudio.app import Studio, create_app
from rtstudio.config import Settings


@pytest.fixture()
def api(tmp_path):
    s = Settings(); s.data_dir = tmp_path; s.projects_dir.mkdir(parents=True, exist_ok=True)
    st = Studio(s)                                   # sin workers: sólo se prueba la API
    srv = uvicorn.Server(uvicorn.Config(create_app(st), host="127.0.0.1", port=0, log_level="error"))
    t = threading.Thread(target=srv.run, daemon=True); t.start()
    while not srv.started: time.sleep(0.05)
    port = srv.servers[0].sockets[0].getsockname()[1]
    def call(path, body=None, method=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode() if body is not None else None,
                                     {"Content-Type": "application/json"}, method=method or ("POST" if body is not None else "GET"))
        try:
            with urllib.request.urlopen(req) as r: return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e: return e.code, e.read().decode()
    yield call, st
    srv.should_exit = True; t.join(5)


def test_index_and_system(api):
    call, st = api
    code, sysd = call("/api/system")
    assert code == 200 and sysd["llm_configured"] is False and sysd["comfyui"]["ok"] is False and sysd["ffmpeg"]


def test_project_requires_story_and_llm_key(api):
    call, st = api
    assert call("/api/projects", {"story": " "})[0] == 400
    pid = call("/api/projects", {"title": "t", "story": "historia"})[1]["id"]
    code, msg = call(f"/api/projects/{pid}/generate", {})
    assert code == 400 and "ANTHROPIC_API_KEY" in msg           # falla explícitamente; no simula


def test_bulk_batch_1000_single_request(api):
    call, st = api
    code, r = call("/api/jobs/batch", [{"kind": "image", "params": {"i": i}, "resource": "gpu", "vram_mb": 9000} for i in range(1000)])
    assert code == 200 and len(set(r["ids"])) == 1000
    assert call("/api/jobs/stats")[1]["image"]["pending"] == 1000
    assert len(call("/api/jobs?limit=50")[1]) == 50


def test_files_path_traversal_blocked(api):
    call, st = api
    assert call("/files/../rt.db")[0] in (404, 400)
    assert call("/files/%2e%2e/rt.db")[0] in (404, 400)
