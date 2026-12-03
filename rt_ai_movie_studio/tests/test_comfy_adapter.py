"""Prueba del protocolo ComfyUI contra un servidor HTTP falso (SOLO valida nuestro cliente, no ComfyUI real)."""
import json, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import pytest
from rtstudio.adapters.comfyui import ComfyBackend, fill_template
from rtstudio.adapters.base import BackendError
from rtstudio.config import Settings

WF = Path(__file__).resolve().parents[1] / "workflows"


class Fake(BaseHTTPRequestHandler):
    prompts = {}
    def log_message(self, *a): pass
    def _j(self, o, code=200):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith("/system_stats"): return self._j({"ok": 1})
        if self.path.startswith("/object_info"):
            return self._j({"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["animagine-xl-4.0.safetensors"]]}}},
                            "CLIPTextEncode": {"input": {"required": {}}}, "EmptyLatentImage": {"input": {"required": {}}},
                            "KSampler": {"input": {"required": {}}}, "SaveImage": {"input": {"required": {}}}, "VAEDecode": {"input": {"required": {}}}})
        if self.path.startswith("/history/"):
            pid = self.path.split("/")[-1]
            return self._j({pid: {"status": {"status_str": "success"}, "outputs": {"7": {"images": [{"filename": "a.png", "subfolder": "rt", "type": "output"}]}}}} if pid in Fake.prompts else {})
        if self.path.startswith("/view"):
            self.send_response(200); self.send_header("Content-Length", "4"); self.end_headers(); self.wfile.write(b"\x89PNG"); return
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); body = self.rfile.read(n)
        if self.path == "/prompt":
            d = json.loads(body); Fake.prompts["p1"] = d["prompt"]; return self._j({"prompt_id": "p1", "node_errors": {}})
        if self.path == "/free": return self._j({})
        if self.path == "/upload/image": return self._j({"name": "up.png"})


@pytest.fixture()
def srv():
    h = HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=h.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{h.server_port}"; h.shutdown()


def settings(url):
    s = Settings(); s.comfy_url = url; s.workflows_dir = WF; return s


def test_fill_template_keeps_types():
    out = fill_template({"a": "{{n}}", "b": "x {{t}}", "c": ["{{n}}"]}, {"n": 5, "t": "hi"})
    assert out == {"a": 5, "b": "x hi", "c": [5]}
    with pytest.raises(BackendError): fill_template({"a": "{{missing}}"}, {})


def test_run_image_roundtrip(srv, tmp_path):
    be = ComfyBackend(settings(srv), poll_s=0.05)
    files = be.run("image", {"prompt": "girl", "negative": "bad", "seed": 7, "width": 512, "height": 512}, tmp_path)
    assert files[0].read_bytes().startswith(b"\x89PNG")
    sent = Fake.prompts["p1"]
    assert sent["2"]["inputs"]["text"] == "girl" and sent["5"]["inputs"]["seed"] == 7 and sent["4"]["inputs"]["width"] == 512


def test_check_workflow_reports_missing_nodes_and_models(srv):
    be = ComfyBackend(settings(srv))
    assert be.check_workflow("image_anime_sdxl")["ok"]
    r = be.check_workflow("video_wan22_i2v")
    assert not r["ok"] and "WanImageToVideo" in r["missing_nodes"]


def test_unreachable_server_is_reported():
    ok, msg = ComfyBackend(settings("http://127.0.0.1:1")).available()
    assert not ok and "inaccesible" in msg
