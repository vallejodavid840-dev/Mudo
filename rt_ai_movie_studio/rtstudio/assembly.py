"""Montaje con FFmpeg: normaliza cada plano (con su audio), une por secuencias (cortes/fundidos),
mezcla música con ducking y concatena segmentos sin recodificar. Memoria constante (ffmpeg en streaming)."""
from __future__ import annotations
import subprocess
from pathlib import Path
from .qc.media import video_info

SR = 48000


class AssemblyError(Exception):
    pass


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise AssemblyError(f"ffmpeg falló: {r.stderr[-600:]}")


def _venc(crf=18, preset="veryfast"):
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2"]


def missing_card(out: Path, seconds: float, w, h, fps, text="MISSING SHOT"):
    _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r={fps}:d={seconds}",
          "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo", "-t", str(seconds),
          "-vf", f"drawtext=text='{text}':fontcolor=white:fontsize=48:x=(w-text_w)/2:y=(h-text_h)/2", *_venc(), str(out)])
    return out


def render_shot(video: Path, audios: list[dict], out: Path, w, h, fps, target: float | None = None):
    """audios: [{path,start,gain_db}]. Si el audio excede el vídeo, se congela el último fotograma."""
    info = video_info(video)
    vdur = info["duration"] if target is None else target
    aend = max([a.get("start", 0) + video_info(a["path"])["duration"] for a in audios] + [0.0]) if audios else 0.0
    total = max(vdur, min(aend, vdur + 3.0))      # extensión máxima 3 s
    pad = max(0.0, total - info["duration"])
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video)]
    for a in audios:
        cmd += ["-i", str(a["path"])]
    cmd += ["-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo"]
    base = len(audios) + 1
    vf = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={fps},"
          f"tpad=stop_mode=clone:stop_duration={pad:.3f},format=yuv420p,setsar=1[v]")
    af = []
    for i, a in enumerate(audios, 1):
        ms = int(a.get("start", 0) * 1000)
        af.append(f"[{i}:a]aresample={SR},aformat=channel_layouts=stereo,adelay={ms}|{ms},volume={a.get('gain_db', 0)}dB[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(1, len(audios) + 1))
    af.append(f"[{base}:a]atrim=0:{total:.3f}[silence]")
    af.append(f"[silence]{mix}amix=inputs={len(audios) + 1}:duration=first:normalize=0,alimiter=limit=0.95[a]")
    cmd += ["-filter_complex", ";".join([vf] + af), "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", *_venc(), str(out)]
    _run(cmd)
    return out


def join_sequence(shot_files: list[Path], transitions: list[str], out: Path, music: Path | None = None, td=0.5):
    """transitions[i] = transición entre i e i+1 (cut|dissolve|fade). Un único ffmpeg por secuencia."""
    n = len(shot_files)
    durs = [video_info(f)["duration"] for f in shot_files]
    if n == 1 and not music:
        out.write_bytes(Path(shot_files[0]).read_bytes()); return out
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for f in shot_files:
        cmd += ["-i", str(f)]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
    parts, vacc, aacc, acc_d = [], "[0:v]", "[0:a]", durs[0]
    for i in range(1, n):
        t = transitions[i - 1] if i - 1 < len(transitions) else "cut"
        vo, ao = f"[vx{i}]", f"[ax{i}]"
        d = min(td, durs[i] / 2, acc_d / 2)
        if t in ("dissolve", "fade") and d > 0.05:
            parts.append(f"{vacc}[{i}:v]xfade=transition={'fade' if t == 'dissolve' else 'fadeblack'}:duration={d:.3f}:offset={acc_d - d:.3f}{vo}")
            parts.append(f"{aacc}[{i}:a]acrossfade=d={d:.3f}{ao}")
            acc_d += durs[i] - d
        else:
            parts.append(f"{vacc}{aacc}[{i}:v][{i}:a]concat=n=2:v=1:a=1{vo}{ao}")
            acc_d += durs[i]
        vacc, aacc = vo, ao
    if music:
        m = n
        parts.append(f"[{m}:a]atrim=0:{acc_d:.3f},afade=t=in:d=1,afade=t=out:st={max(0, acc_d - 2):.3f}:d=2,volume=0.35[mus]")
        parts.append(f"{aacc}asplit=2[dlg][sc]")
        parts.append("[mus][sc]sidechaincompress=threshold=0.03:ratio=10:attack=20:release=400[duck]")
        parts.append("[dlg][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[afin]")
        aacc = "[afin]"
    raw = lambda x: x.strip("[]") if x[1:2].isdigit() and ":" in x else x   # entrada directa (p.ej. [0:v]) se mapea sin corchetes
    cmd += ["-filter_complex", ";".join(parts), "-map", raw(vacc), "-map", raw(aacc), *_venc(), str(out)]
    _run(cmd)
    return out


def concat_segments(segs: list[Path], out: Path):
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{Path(s).resolve()}'\n" for s in segs))
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)])
    lst.unlink(missing_ok=True)
    return out
