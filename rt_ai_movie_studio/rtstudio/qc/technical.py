"""Nivel A: análisis técnico del archivo."""
from __future__ import annotations
from pathlib import Path
from .media import video_info, decode_errors
from .types import Defect


def check_file(path, expected: dict, tol=0.5) -> tuple[list[Defect], dict]:
    d: list[Defect] = []
    p = Path(path)
    if not p.exists() or p.stat().st_size < 1000:
        return [Defect("A", "file_missing", "critical", "archivo inexistente o vacío")], {}
    try:
        info = video_info(p)
    except Exception as e:
        return [Defect("A", "unreadable", "critical", f"ffprobe no puede leer el archivo: {e}")], {}
    if "width" not in info:
        return [Defect("A", "no_video_stream", "critical", "sin pista de vídeo")], info
    err = decode_errors(p)
    if err:
        d.append(Defect("A", "decode_error", "major", f"errores de decodificación: {err[:200]}",
                        cause="archivo corrupto o truncado"))
    exp_d = expected.get("duration")
    if exp_d and abs(info["duration"] - exp_d) > max(tol, exp_d * 0.25):
        d.append(Defect("A", "duration_mismatch", "major",
                        f"duración {info['duration']:.2f}s, esperada ≈{exp_d:.2f}s",
                        cause="el modelo generó un número de fotogramas distinto"))
    ew, eh = expected.get("width"), expected.get("height")
    if ew and (info["width"] < ew * 0.5 or info["height"] < eh * 0.5):
        d.append(Defect("A", "low_resolution", "major", f"resolución {info['width']}x{info['height']} muy inferior a {ew}x{eh}"))
    if info.get("fps", 0) < 8:
        d.append(Defect("A", "low_fps", "major", f"fps={info.get('fps', 0):.1f}"))
    return d, info
