#!/usr/bin/env python3
"""Validación REAL de ComfyUI en el pod. Ejecutar EN EL POD:  python validate_comfy.py [--video]
Escribe validation_report.json + imágenes/vídeos en validation_out/. No descarga modelos ni modifica ComfyUI.
Mide tiempo y VRAM máxima (nvidia-smi cada 0.5 s). Todo se informa tal cual; nada se simula."""
import argparse, json, os, shutil, subprocess, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from rtstudio.config import Settings
from rtstudio.adapters.comfyui import ComfyBackend, _http

OUT = Path("validation_out"); OUT.mkdir(exist_ok=True)
R = {"started": time.strftime("%F %T")}


def sh(c):
    try: return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e: return f"error: {e}"


def vram_used():
    """MB usados en la GPU: nvidia-smi si existe; si no (p.ej. validando por HTTP), /system_stats de ComfyUI."""
    try:
        d = json.loads(_http(S.comfy_url + "/system_stats", timeout=10))["devices"][0]
        return round((d["vram_total"] - d["vram_free"]) / 2**20)
    except Exception:
        pass
    try: return int(sh("nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits").splitlines()[0])
    except Exception: return None


class Peak(threading.Thread):
    def __init__(self): super().__init__(daemon=True); self.peak = 0; self.stop = False
    def run(self):
        while not self.stop:
            v = vram_used(); self.peak = max(self.peak, v or 0); time.sleep(0.5)


def timed(fn):
    p = Peak(); base = vram_used(); p.start(); t = time.time()
    try: res, err = fn(), None
    except Exception as e: res, err = None, f"{type(e).__name__}: {e}"
    p.stop = True; p.join(2)
    return res, err, {"seconds": round(time.time() - t, 1), "vram_base_mb": base, "vram_peak_mb": p.peak or None}


ap = argparse.ArgumentParser(); ap.add_argument("--video", action="store_true"); ap.add_argument("--img-size", default="1024x1024"); ap.add_argument("--models-json", help="sobrescribe Settings.comfy_models")
a = ap.parse_args()
s = Settings.load("data_validation"); S = s
if a.models_json: s.comfy_models.update(json.loads(a.models_json))
s.workflows_dir = Path(__file__).parent / "workflows"
R["system"] = {"gpu": sh("nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv,noheader"),
               "cpu": os.cpu_count(), "ram": sh("free -g | sed -n 2p"), "disk": sh("df -h / /workspace 2>/dev/null")}
be = ComfyBackend(s, poll_s=1.0, timeout_s=3600)
ok, msg = be.available(); R["comfyui"] = {"ok": ok, "detail": msg}
if not ok:
    Path("validation_report.json").write_text(json.dumps(R, indent=2)); sys.exit(msg)
R["comfy_stats"] = json.loads(_http(s.comfy_url + "/system_stats", timeout=10))
info = be.object_info()
R["nodes_total"] = len(info)
R["custom_nodes_dirs"] = sh("ls -1 $(dirname $(find / -maxdepth 4 -type d -name custom_nodes 2>/dev/null | head -1)) 2>/dev/null | head -0; find / -maxdepth 5 -type d -name custom_nodes 2>/dev/null | head -3 | xargs -I{} ls {}")
need = ["WanImageToVideo", "Wan22ImageToVideoLatent", "CreateVideo", "SaveVideo", "ModelSamplingSD3", "KSamplerAdvanced", "UNETLoader", "CLIPLoader"]
R["nodes_present"] = {n: n in info for n in need}
def options(cls, field):
    try: return info[cls]["input"]["required"][field][0]
    except Exception: return None
R["models_installed"] = {"checkpoints": options("CheckpointLoaderSimple", "ckpt_name"), "unet": options("UNETLoader", "unet_name"),
                        "clip": options("CLIPLoader", "clip_name"), "vae": options("VAELoader", "vae_name"), "loras": options("LoraLoader", "lora_name")}
R["workflow_checks"] = [be.check_workflow(n) for n in ("image_anime_sdxl", "video_wan22_i2v", "video_wan22_i2v_lightning", "audio_music_acestep")]
print(json.dumps({k: R[k] for k in ("system", "nodes_present", "models_installed", "workflow_checks")}, indent=2))

# --- imagen real ---
img_ok = R["workflow_checks"][0]["ok"]
if img_ok:
    f, err, m = timed(lambda: be.run("image", {"prompt": "anime, 1girl, silver hair, blue eyes, school uniform, cherry blossoms, masterpiece, best quality",
                                               "negative": "lowres, bad anatomy, bad hands, text, watermark", "seed": 42, "width": int(a.img_size.split("x")[0]), "height": int(a.img_size.split("x")[1])}, OUT))
    R["image"] = {"file": str(f[0]) if f else None, "error": err, **m}
else:
    R["image"] = {"skipped": "faltan nodos/modelos SDXL (ver workflow_checks)"}
# --- vídeo real (I2V a partir de la imagen) ---
if a.video and R["image"].get("file") and R["workflow_checks"][1]["ok"]:
    f, err, m = timed(lambda: be.run("video", {"prompt": "anime girl, hair and petals moving gently in the wind, smooth motion", "negative": "blur, deformed, flicker",
                                               "init_image": R["image"]["file"], "seed": 7, "width": 832, "height": 480, "length": 33, "video_fps": 16}, OUT))
    R["video"] = {"file": str(f[0]) if f else None, "error": err, **m}
    if f:
        from rtstudio.qc.runner import QCRunner
        rep = QCRunner(s, None).inspect_shot(f[0], {"duration": 33 / 16, "action": "x"}, Path(R["image"]["file"]), [], [])
        R["video"]["qc"] = rep.to_dict()
elif a.video:
    R["video"] = {"skipped": "falta imagen o nodos/modelos Wan (ver workflow_checks)"}
R["finished"] = time.strftime("%F %T")
Path("validation_report.json").write_text(json.dumps(R, indent=2, ensure_ascii=False))
print("\nINFORME:", Path("validation_report.json").resolve()); print(json.dumps({k: R.get(k) for k in ("image", "video")}, indent=2, ensure_ascii=False)[:3000])
