"""Utilidades de medios (ffprobe/ffmpeg). Los fotogramas se leen en streaming por tuberías:
nunca se carga una película completa en memoria."""
from __future__ import annotations
import json, subprocess
from pathlib import Path
import numpy as np


def probe(path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:] or "ffprobe falló")
    return json.loads(r.stdout)


def video_info(path) -> dict:
    p = probe(path)
    v = next((s for s in p["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in p["streams"] if s["codec_type"] == "audio"), None)
    info = {"format": p["format"].get("format_name"), "duration": float(p["format"].get("duration", 0) or 0),
            "has_audio": a is not None, "audio_codec": a and a.get("codec_name")}
    if v:
        n, d = (v.get("avg_frame_rate") or "0/1").split("/")
        info.update(width=int(v["width"]), height=int(v["height"]), codec=v["codec_name"],
                    fps=float(n) / float(d) if float(d) else 0.0, nb_frames=int(v.get("nb_frames") or 0),
                    pix_fmt=v.get("pix_fmt"))
        if info["duration"] == 0 and v.get("duration"):
            info["duration"] = float(v["duration"])
    return info


def decode_errors(path) -> str:
    r = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], capture_output=True, text=True)
    return r.stderr.strip()[-400:] if r.returncode else ""


def iter_frames(path, fps: float, w: int = 320, h: int = 180, gray=False, start=0.0, duration=None):
    """Genera (índice, frame np.uint8) a fps dado. Memoria constante."""
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(path)]
    if duration:
        cmd += ["-t", str(duration)]
    cmd += ["-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray" if gray else "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    ch = 1 if gray else 3
    size = w * h * ch
    i = 0
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            a = np.frombuffer(buf, np.uint8)
            yield i, (a.reshape(h, w) if gray else a.reshape(h, w, 3))
            i += 1
    finally:
        p.stdout.close(); p.kill(); p.wait()


def extract_frame(path, t: float, out: Path, w=768):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(max(0, t)), "-i", str(path), "-frames:v", "1",
                    "-vf", f"scale={w}:-2", str(out)], check=True)
    return out
