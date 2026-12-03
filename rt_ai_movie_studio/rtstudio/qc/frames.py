"""Nivel B (fotogramas) y C (temporal). Visión clásica en CPU con OpenCV/NumPy."""
from __future__ import annotations
import cv2
import numpy as np
from .media import iter_frames
from .types import Defect


def analyze_video(path, fps: float, expect_single_take=True, thr: dict | None = None) -> tuple[list[Defect], dict]:
    T = {"black": 12.0, "blur_rel": 0.35, "freeze_eps": 0.15, "freeze_s": 1.0, "cut_abs": 38.0, "cut_ratio": 6.0,
         "flicker": 2.2, "flow_spike": 6.0, "glitch_z": 8.0, **(thr or {})}
    D: list[Defect] = []
    lum, sharp, diffs, flows, hist = [], [], [], [], []
    prev = prev_g = None
    for i, f in iter_frames(path, fps, 320, 180):
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        lum.append(float(g.mean()))
        sharp.append(float(cv2.Laplacian(g, cv2.CV_64F).var()))
        h = cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 8], [0, 180, 0, 256])
        hist.append(cv2.normalize(h, h, alpha=1, norm_type=cv2.NORM_L1).flatten())
        if prev_g is not None:
            diffs.append(float(np.abs(g.astype(np.int16) - prev_g.astype(np.int16)).mean()))
            sm = cv2.resize(g, (160, 90)); pm = cv2.resize(prev_g, (160, 90))
            fl = cv2.calcOpticalFlowFarneback(pm, sm, None, 0.5, 2, 15, 2, 5, 1.1, 0)
            flows.append(float(np.linalg.norm(fl, axis=2).mean()))
        prev_g = g
    n = len(lum)
    m = {"frames_analyzed": n}
    if n < 3:
        return [Defect("B", "too_few_frames", "major", f"solo {n} fotogramas analizables")], m
    lum_a, sh, df, fl = map(np.array, (lum, sharp, diffs, flows))
    t = lambda i: i / fps

    # ---- B: fotogramas individuales ----
    for i in np.where(lum_a < T["black"])[0][:1]:
        D.append(Defect("B", "black_frames", "major", f"fotogramas negros ({(lum_a < T['black']).sum()} de {n})", t(i), t(i), "fallo de decodificación o generación"))
    over = np.where(lum_a > 245)[0]
    if len(over):
        D.append(Defect("B", "blown_out", "major", f"{len(over)} fotogramas sobreexpuestos", t(over[0]), t(over[-1]), "error de iluminación"))
    med_sh = float(np.median(sh))
    metrics_blur = float(med_sh)
    m["median_sharpness"] = metrics_blur
    if med_sh < 3.0:
        D.append(Defect("B", "blurry", "major", f"imagen muy borrosa (nitidez mediana {med_sh:.1f})", 0, t(n - 1), "poca nitidez / pocos pasos de muestreo"))
    sharp_drop = np.where(sh < med_sh * T["blur_rel"])[0]
    if med_sh > 3 and len(sharp_drop) >= 2:
        D.append(Defect("B", "blur_burst", "minor", f"{len(sharp_drop)} fotogramas bruscamente borrosos", t(sharp_drop[0]), t(sharp_drop[-1])))
    # picos de nitidez anómalos = artefactos/ruido (glitch)
    mad = float(np.median(np.abs(sh - med_sh))) or 1.0
    z = (sh - med_sh) / (1.4826 * mad)
    gl = np.where(z > T["glitch_z"])[0]
    if len(gl) and len(gl) <= max(3, n // 10):
        D.append(Defect("B", "glitch", "major", f"{len(gl)} fotogramas con artefactos/ruido súbito", t(gl[0]), t(gl[-1]), "artefacto del modelo o de compresión"))

    # ---- C: temporal ----
    m.update(mean_motion=float(df.mean()), flow_mean=float(fl.mean()))
    med_d = float(np.median(df))
    # cortes de escena no intencionados
    cuts = [i for i in range(len(df)) if df[i] > T["cut_abs"] and df[i] > T["cut_ratio"] * max(med_d, 1.0)
            and float(cv2.compareHist(hist[i], hist[i + 1], cv2.HISTCMP_BHATTACHARYYA)) > 0.35]
    if cuts and expect_single_take:
        D.append(Defect("C", "unintended_cut", "major", f"{len(cuts)} corte(s) de escena/cambio brusco en un plano continuo",
                        t(cuts[0] + 1), t(cuts[-1] + 1), "el modelo cambió de escena o identidad"))
    # congelación
    still = df < T["freeze_eps"]
    run = best = 0; end = 0
    for i, s in enumerate(still):
        run = run + 1 if s else 0
        if run > best:
            best, end = run, i
    if best / fps >= T["freeze_s"] and best < len(df) - 1:
        D.append(Defect("C", "frozen_frames", "major", f"imagen congelada {best / fps:.1f}s", t(end - best + 1), t(end + 1), "animación estancada"))
    elif best == len(df) and n / fps >= 1.5:
        D.append(Defect("C", "no_motion", "minor", "no hay movimiento en todo el plano", 0, t(n - 1), "el modelo no animó la imagen"))
    # parpadeo / flicker: 2ª derivada de la luminancia
    d2 = np.abs(lum_a[2:] - 2 * lum_a[1:-1] + lum_a[:-2])
    flick = float(np.median(d2))
    m["flicker_index"] = flick
    sign = np.sign(np.diff(lum_a))
    alternations = float((sign[1:] * sign[:-1] < 0).mean()) if len(sign) > 2 else 0
    if flick > T["flicker"] and alternations > 0.6:
        D.append(Defect("C", "flicker", "major", f"parpadeo de luminancia (índice {flick:.1f}, alternancia {alternations:.0%})", 0, t(n - 1), "inestabilidad temporal / iluminación"))
    # saltos de movimiento (teleport / animación entrecortada)
    if len(fl) > 6:
        mf = float(np.median(fl)); mad_f = float(np.median(np.abs(fl - mf))) or 0.05
        zf = (fl - mf) / (1.4826 * mad_f)
        sp = [i for i in np.where(zf > T["flow_spike"])[0] if fl[i] > 3 * max(mf, 0.1) and i not in cuts]
        if sp:
            D.append(Defect("C", "motion_spike", "major", f"{len(sp)} salto(s) de movimiento (animación entrecortada/teletransporte)", t(sp[0] + 1), t(sp[-1] + 1), "movimiento no coherente"))
    return D, m
