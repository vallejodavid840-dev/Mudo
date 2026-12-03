"""Orquesta los niveles de inspección por plano y la inspección final. Cada nivel queda registrado como
pass/fail/skipped/error: lo no ejecutado NUNCA se informa como aprobado."""
from __future__ import annotations
import json
from pathlib import Path
from .types import QCReport, Defect
from . import technical, frames, identity, audio, vlm
from .media import iter_frames, video_info


class QCRunner:
    def __init__(self, settings, llm=None):
        self.s, self.llm = settings, llm
        self._emb = None

    @property
    def emb(self):
        if self._emb is None:
            self._emb = identity.Embedder(use_clip=True)
        return self._emb

    def _lvl(self, rep, level, fn):
        try:
            res = fn()
            ds = res if isinstance(res, list) else res[0]
            rep.defects += ds
            rep.levels[level] = "fail" if any(d.level == level and d.severity != "minor" for d in ds) else "pass"
            return res
        except Exception as e:
            rep.levels[level] = f"error: {e}"[:200]

    def inspect_shot(self, video: Path, shot: dict, keyframe: Path | None, refs: list[Path],
                     audio_files: list[dict], prev_video: Path | None = None, prev_same_scene=False) -> QCReport:
        rep = QCReport(target=str(video))
        exp = {"duration": shot.get("duration"), "width": self.s.width, "height": self.s.height}
        res = self._lvl(rep, "A", lambda: technical.check_file(video, exp))
        if res:
            rep.metrics["file"] = res[1]
        if any(d.code in ("file_missing", "unreadable", "no_video_stream") for d in rep.defects):
            for l in "BCDEF":
                rep.levels[l] = "skipped: archivo inválido"
            return rep
        fps = self.s.qc_sample_fps
        native = max(1.0, rep.metrics.get("file", {}).get("fps") or self.s.fps)
        r = self._lvl(rep, "B", lambda: frames.analyze_video(video, min(native, 30.0)))
        if r:
            rep.metrics["frames"] = r[1]
        if r is not None:   # un único barrido sirve a B y C; cada defecto lleva su nivel
            for L in "BC":
                rep.levels[L] = "fail" if any(d.level == L and d.severity != "minor" for d in rep.defects) else "pass"
        else:
            rep.levels["C"] = rep.levels["B"]
        # D: identidad (CPU) + multimodal
        r = self._lvl(rep, "D", lambda: identity.check_identity(video, fps, keyframe, [str(x) for x in refs], self.emb))
        if r:
            rep.metrics["identity"] = r[1]
        if self.s.use_vlm_qc and self.llm and self.llm.configured:
            try:
                rep.defects += vlm.inspect(self.llm, video, refs, shot.get("action", ""))
                rep.levels["D"] = "fail" if any(d.level == "D" and d.severity != "minor" for d in rep.defects) else rep.levels["D"]
                rep.metrics["vlm"] = "ejecutado"
            except Exception as e:
                rep.metrics["vlm"] = f"error: {str(e)[:120]}"
        else:
            rep.metrics["vlm"] = "omitido (sin ANTHROPIC_API_KEY o desactivado): anatomía/rostros/manos/física NO verificados"
        # E: continuidad
        if prev_video and prev_same_scene:
            self._lvl(rep, "E", lambda: identity.check_continuity(prev_video, video, self.emb))
        else:
            rep.levels["E"] = "skipped: sin plano previo en el mismo escenario"
        # F: audio
        if audio_files:
            def fa():
                ds, st = [], []
                for a in audio_files:
                    d, s = audio.check_audio_file(a["path"], a["kind"], shot.get("duration"), a.get("start", 0.0))
                    ds += d; st.append(s)
                rep.metrics["audio"] = st
                return ds
            self._lvl(rep, "F", fa)
        else:
            rep.levels["F"] = "skipped: el plano no tiene audio propio"
        return rep

    def inspect_final(self, movie: Path, expected_duration: float, shot_durations: list[float]) -> QCReport:
        """G: película completa, por streaming (baja memoria)."""
        rep = QCReport(target=str(movie))
        res = self._lvl(rep, "G", lambda: technical.check_file(movie, {"duration": expected_duration, "width": self.s.width, "height": self.s.height}, tol=1.0))
        info = res[1] if res else {}
        rep.metrics["file"] = info
        if not info.get("has_audio"):
            rep.defects.append(Defect("G", "no_audio_track", "major", "la película final no tiene pista de audio"))
        else:
            d, st = audio.check_audio_file(movie, "mix", None)
            rep.defects += [x for x in d if x.code != "audio_empty"]
            rep.metrics["audio"] = st
        # barrido a 2 fps buscando negros / congelaciones largas en toda la película
        black = 0; prev = None; still_run = 0; worst = 0; i_end = 0
        import numpy as np
        for i, f in iter_frames(movie, 2.0, 160, 90, gray=True):
            black += 1 if f.mean() < 8 else 0
            if prev is not None:
                still_run = still_run + 1 if np.abs(f.astype(int) - prev.astype(int)).mean() < 0.15 else 0
                if still_run > worst: worst, i_end = still_run, i
            prev = f
        rep.metrics["black_frames_2fps"] = black
        if worst >= 10:
            rep.defects.append(Defect("G", "long_freeze", "major", f"imagen congelada ≈{worst / 2:.0f}s en la película", (i_end - worst) / 2, i_end / 2))
        if black > 4:
            rep.defects.append(Defect("G", "black_segments", "major", f"{black / 2:.0f}s de negro en la película"))
        rep.levels["G"] = "fail" if any(d.severity in ("major", "critical") for d in rep.defects) else "pass"
        return rep
