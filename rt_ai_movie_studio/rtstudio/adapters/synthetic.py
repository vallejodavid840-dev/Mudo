"""BACKEND SOLO PARA PRUEBAS DE FONTANERÍA (no es un generador de IA).
Produce imágenes/vídeos/audio sintéticos con Pillow+ffmpeg, rotulados 'SYNTHETIC TEST', para verificar
cola, QC, reparación y montaje sin GPU. Hay que activarlo explícitamente en settings.backends."""
from __future__ import annotations
import hashlib, subprocess
from pathlib import Path
from PIL import Image, ImageDraw
from .base import Backend, BackendError


def _color(seed: str):
    h = hashlib.md5(seed.encode()).digest()
    return tuple(60 + h[i] % 160 for i in range(3))


class SyntheticBackend(Backend):
    name = "synthetic"

    def __init__(self, settings):
        self.s = settings

    def available(self):
        return True, "sintético (SOLO PRUEBAS)"

    def run(self, kind, params, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        tag = hashlib.md5(repr(sorted(params.items())).encode()).hexdigest()[:10]
        w, h = int(params.get("width", self.s.width)), int(params.get("height", self.s.height))
        if kind == "image":
            img = Image.new("RGB", (w, h), _color(str(params.get("prompt", ""))[:40]))
            d = ImageDraw.Draw(img)
            d.ellipse((w * .35, h * .2, w * .65, h * .8), fill=_color(str(params.get("subject", "x"))))
            d.text((10, 10), "SYNTHETIC TEST", fill=(255, 255, 255))
            p = out_dir / f"img_{tag}.png"
            img.save(p)
            return [p]
        if kind == "video":
            dur = float(params.get("seconds", 2))
            fps = int(params.get("video_fps") or params.get("fps") or self.s.fps)
            p = out_dir / f"vid_{tag}.mp4"
            src = params.get("init_image")
            inp = ["-loop", "1", "-i", str(src)] if src else ["-f", "lavfi", "-i", f"testsrc2=s={w}x{h}:r={fps}"]
            vf = (f"scale={w}:{h},crop=w=iw*0.9:h=ih*0.9:x='(iw-ow)/2+sin(t*3)*iw*0.04':y='(ih-oh)/2+cos(t*2)*ih*0.03',scale={w}:{h}"
                  if src else "null")
            cmd = ["ffmpeg", "-y", "-v", "error", *inp, "-t", str(dur), "-vf", vf, "-r", str(fps),
                   "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "veryfast", str(p)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode:
                raise BackendError(r.stderr[-400:])
            return [p]
        if kind in ("tts", "music", "sfx"):
            dur = float(params.get("duration", 2))
            freq = 200 + int(tag[:3], 16) % 600
            p = out_dir / f"{kind}_{tag}.wav"
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                                f"sine=frequency={freq}:duration={dur}", "-ar", "44100", "-ac", "2", str(p)],
                               capture_output=True, text=True)
            if r.returncode:
                raise BackendError(r.stderr[-400:])
            return [p]
        raise BackendError(f"synthetic no soporta {kind}")
