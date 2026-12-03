"""Adaptador ComfyUI vía API HTTP (/prompt, /history, /view, /upload/image, /object_info, /free).
Las plantillas de workflow (formato API) viven en workflows/*.json con marcadores {{clave}}."""
from __future__ import annotations
import json, mimetypes, re, time, urllib.error, urllib.parse, urllib.request, uuid
from pathlib import Path
from .base import Backend, BackendError

WORKFLOW_FOR_KIND = {"image": "image_anime_sdxl", "video": "video_wan22_i2v", "music": "audio_music_acestep"}
_PH = re.compile(r"\{\{(\w+)\}\}")


def _http(url, data=None, headers=None, timeout=60, method=None):
    # Cloudflare (proxy de RunPod) rechaza el User-Agent por defecto de urllib (error 1010)
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "rtstudio/0.1", **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise BackendError(f"HTTP {e.code} en {url}: {e.read()[:500]!r}")
    except urllib.error.URLError as e:
        raise BackendError(f"ComfyUI inaccesible ({url}): {e.reason}")


def fill_template(node, values: dict):
    """Sustituye {{clave}}. Si el string es exactamente un marcador conserva el tipo (int/float)."""
    if isinstance(node, dict):
        return {k: fill_template(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [fill_template(v, values) for v in node]
    if isinstance(node, str):
        m = _PH.fullmatch(node)
        if m:
            if m.group(1) not in values:
                raise BackendError(f"falta parámetro de workflow: {m.group(1)}")
            return values[m.group(1)]
        return _PH.sub(lambda m: str(values.get(m.group(1), m.group(0))), node)
    return node


class ComfyBackend(Backend):
    name = "comfyui"

    def __init__(self, settings, poll_s=1.0, timeout_s=3600):
        self.s, self.url, self.poll_s, self.timeout_s = settings, settings.comfy_url.rstrip("/"), poll_s, timeout_s

    # ---- diagnóstico (no inventa: pregunta al servidor) ----
    def available(self):
        try:
            json.loads(_http(self.url + "/system_stats", timeout=5))
            return True, "ComfyUI responde"
        except BackendError as e:
            return False, str(e)

    def object_info(self) -> dict:
        return json.loads(_http(self.url + "/object_info", timeout=120))

    def check_workflow(self, name: str, values: dict | None = None) -> dict:
        """Verifica que los nodos y los modelos que usa la plantilla existen en ESTE servidor."""
        wf = self._load(name)
        info = self.object_info()
        missing_nodes, missing_models = [], []
        vals = {**self.s.comfy_models, **(values or {})}
        for nid, node in wf.items():
            ct = node["class_type"]
            if ct not in info:
                missing_nodes.append(ct); continue
            req = {**info[ct].get("input", {}).get("required", {}), **info[ct].get("input", {}).get("optional", {})}
            for k, v in node.get("inputs", {}).items():
                if isinstance(v, str) and k in req and isinstance(req[k][0], list):
                    real = _PH.fullmatch(v)
                    val = vals.get(real.group(1)) if real else v
                    if val is not None and val not in req[k][0]:
                        missing_models.append(f"{ct}.{k}={val}")
        return {"workflow": name, "ok": not missing_nodes and not missing_models,
                "missing_nodes": sorted(set(missing_nodes)), "missing_models": sorted(set(missing_models))}

    def free_memory(self):
        try:
            _http(self.url + "/free", json.dumps({"unload_models": True, "free_memory": True}).encode(),
                  {"Content-Type": "application/json"}, 30)
        except BackendError:
            pass

    # ---- ejecución ----
    def _load(self, name):
        p = Path(self.s.workflows_dir) / f"{name}.json"
        if not p.exists():
            raise BackendError(f"plantilla de workflow ausente: {p}")
        wf = json.loads(p.read_text())
        return {k: v for k, v in wf.items() if not k.startswith("_")}

    def upload(self, path: Path) -> str:
        b = uuid.uuid4().hex
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = (f"--{b}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{path.name}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n").encode() + path.read_bytes() + (
            f"\r\n--{b}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{b}--\r\n").encode()
        r = json.loads(_http(self.url + "/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={b}"}, 120))
        return r["name"]

    def run(self, kind, params, out_dir):
        name = params.get("workflow") or (self.s.video_workflow if kind == "video" else WORKFLOW_FOR_KIND.get(kind))
        if not name:
            raise BackendError(f"sin workflow para '{kind}'")
        values = {**self.s.comfy_models, "width": self.s.width, "height": self.s.height, "fps": self.s.fps, **params}
        for key in ("init_image", "ref_image"):          # imágenes locales -> input de ComfyUI
            if values.get(key):
                values[key] = self.upload(Path(values[key]))
        wf = fill_template(self._load(name), values)
        cid = uuid.uuid4().hex
        resp = json.loads(_http(self.url + "/prompt", json.dumps({"prompt": wf, "client_id": cid}).encode(),
                                {"Content-Type": "application/json"}, 60))
        if resp.get("node_errors"):
            raise BackendError(f"workflow rechazado: {json.dumps(resp['node_errors'])[:800]}")
        pid = resp["prompt_id"]
        t0 = time.time()
        while True:
            h = json.loads(_http(f"{self.url}/history/{pid}", timeout=30))
            if pid in h:
                st = h[pid].get("status", {})
                if st.get("status_str") == "error":
                    raise BackendError(f"ComfyUI error: {json.dumps(st.get('messages'))[-800:]}")
                if h[pid].get("outputs"):
                    break
            if time.time() - t0 > self.timeout_s:
                raise BackendError("timeout esperando a ComfyUI")
            time.sleep(self.poll_s)
        out_dir.mkdir(parents=True, exist_ok=True)
        files = []
        for node_out in h[pid]["outputs"].values():
            for key in ("images", "videos", "gifs", "audio"):
                for f in node_out.get(key, []):
                    if f.get("type") == "temp":
                        continue
                    q = urllib.parse.urlencode({"filename": f["filename"], "subfolder": f.get("subfolder", ""), "type": f.get("type", "output")})
                    dst = out_dir / f"{uuid.uuid4().hex[:8]}_{f['filename']}"
                    dst.write_bytes(_http(f"{self.url}/view?{q}", timeout=600))
                    files.append(dst)
        if not files:
            raise BackendError("ComfyUI no devolvió archivos")
        return files
