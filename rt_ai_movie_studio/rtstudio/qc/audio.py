"""Nivel F: inspección de audio y sincronización (ffmpeg: volumedetect/astats/silencedetect).
LIMITACIÓN REAL: la sincronía labial fotograma a fotograma NO se verifica aquí (requiere un modelo
tipo SyncNet); sólo se comprueba duración, inicio del habla vs. diálogo previsto, silencios y clipping."""
from __future__ import annotations
import re, subprocess
from .media import probe
from .types import Defect


def audio_stats(path) -> dict:
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "volumedetect,astats=metadata=0,silencedetect=n=-45dB:d=0.4",
                        "-vn", "-f", "null", "-"], capture_output=True, text=True)
    t = r.stderr
    g = lambda pat: (float(m.group(1)) if (m := re.search(pat, t)) else None)
    sil = [(float(a), float(b)) for a, b in zip(re.findall(r"silence_start: ([\d.]+)", t), re.findall(r"silence_end: ([\d.]+)", t))]
    return {"mean_db": g(r"mean_volume: (-?[\d.]+) dB"), "max_db": g(r"max_volume: (-?[\d.]+) dB"),
            "peak_db": g(r"Peak level dB: (-?[\d.]+)"), "clip_samples": max([float(x) for x in re.findall(r"(?<!Abs )Peak count: (\d+)", t)] or [0.0]) if (g(r"Peak level dB: (-?[\d.]+)") or -99) > -0.2 else 0.0,
            "silences": sil, "leading_silence": (sil[0][1] if sil and sil[0][0] < 0.05 else 0.0)}


def check_audio_file(path, kind: str, expected_duration: float | None, expected_start: float = 0.0) -> tuple[list[Defect], dict]:
    D: list[Defect] = []
    try:
        pr = probe(path)
        dur = float(pr["format"].get("duration", 0))
    except Exception as e:
        return [Defect("F", "audio_unreadable", "critical", f"audio ilegible: {e}")], {}
    st = audio_stats(path)
    st["duration"] = dur
    if dur < 0.2:
        D.append(Defect("F", "audio_empty", "critical", "audio vacío"))
    if st["mean_db"] is not None and st["mean_db"] < -50:
        D.append(Defect("F", "audio_silent", "major", f"audio casi mudo (media {st['mean_db']} dB)"))
    if st["clip_samples"] and st["clip_samples"] > 50:
        D.append(Defect("F", "audio_clipping", "major", f"{int(st['clip_samples'])} muestras saturadas", cause="volumen excesivo del TTS/SFX"))
    if kind == "tts":
        lead = st["leading_silence"]
        if lead > 1.5:
            D.append(Defect("F", "late_speech_onset", "minor", f"la voz empieza tras {lead:.1f}s de silencio", 0, lead, "desincronización probable con el plano"))
        if expected_duration and dur + expected_start > expected_duration + 0.35:
            D.append(Defect("F", "dialogue_overruns_shot", "major",
                            f"el diálogo ({dur:.1f}s desde {expected_start:.1f}s) excede el plano ({expected_duration:.1f}s)",
                            cause="línea demasiado larga para la duración del plano"))
    return D, st
