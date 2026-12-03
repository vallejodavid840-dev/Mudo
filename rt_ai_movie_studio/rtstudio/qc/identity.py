"""Niveles D (referencias) y E (continuidad entre planos).
Embedder CPU por defecto: histograma HSV + paleta dominante (señal GROSERA: detecta cambios de
color de pelo/ropa y deriva global, no rasgos faciales finos). Con open_clip instalado se usa CLIP.
El análisis fino de rostro/anatomía lo hace la inspección multimodal (vlm.py)."""
from __future__ import annotations
import cv2
import numpy as np
from .media import iter_frames
from .types import Defect


def _hsv_hist(img):
    """Histograma H-S suavizado (evita que un pequeño corrimiento de color cambie de casilla)."""
    h = cv2.calcHist([cv2.cvtColor(img, cv2.COLOR_BGR2HSV)], [0, 1], None, [18, 8], [0, 180, 0, 256])
    h = cv2.GaussianBlur(h, (5, 5), 1.5)
    return cv2.normalize(h, h, alpha=1, norm_type=cv2.NORM_L1).flatten()


def _thumb(img):
    return cv2.GaussianBlur(cv2.resize(img, (32, 18), interpolation=cv2.INTER_AREA), (3, 3), 0).astype(np.float32)


def _coarse_sim(a, b) -> float:
    """Similitud 0..1 = 50% color (histograma) + 50% disposición espacial (miniatura)."""
    hist = 1.0 - float(cv2.compareHist(_hsv_hist(a).astype(np.float32), _hsv_hist(b).astype(np.float32), cv2.HISTCMP_BHATTACHARYYA))
    thumb = max(0.0, 1.0 - float(np.abs(_thumb(a) - _thumb(b)).mean()) / 64.0)
    return 0.5 * hist + 0.5 * thumb


def _clip_embedder():
    try:
        import open_clip, torch  # noqa
        from PIL import Image
        model, _, pre = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
        model.eval()
        def emb(bgr):
            with torch.no_grad():
                x = pre(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))).unsqueeze(0)
                v = model.encode_image(x)[0].numpy()
            return v / np.linalg.norm(v)
        return emb, "clip"
    except Exception:
        return None, "hsv"


class Embedder:
    def __init__(self, use_clip=False):
        self.fn, self.kind = _clip_embedder() if use_clip else (None, "hsv")

    def sim(self, a, b) -> float:
        if self.fn:
            return float(np.dot(self.fn(a), self.fn(b)))
        return _coarse_sim(a, b)


def dominant_colors(img_bgr, k=4):
    """Paleta dominante ignorando el color de fondo (esquinas)."""
    small = cv2.resize(img_bgr, (96, 96)).reshape(-1, 3).astype(np.float32)
    corners = np.array([img_bgr[2, 2], img_bgr[2, -3], img_bgr[-3, 2], img_bgr[-3, -3]], np.float32).mean(0)
    keep = small[np.linalg.norm(small - corners, axis=1) > 40]
    if len(keep) < 50:
        return []
    _, _, c = cv2.kmeans(keep, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    return [x for x in c]


def check_identity(video, fps, keyframe_path, ref_paths: list[str], embedder: Embedder, drift_thr=0.55, palette_thr=70.0):
    """D: deriva de identidad respecto al fotograma clave (generado desde la referencia) y presencia de la paleta."""
    D: list[Defect] = []
    met = {"embedder": embedder.kind}
    key = cv2.imread(str(keyframe_path)) if keyframe_path else None
    frames = [(i, f) for i, f in iter_frames(video, max(1.0, fps / 4), 320, 180)]
    if not frames:
        return [Defect("D", "no_frames", "major", "sin fotogramas para comparar")], met
    if key is not None:
        key = cv2.resize(key, (320, 180))
        sims = [embedder.sim(key, f) for _, f in frames]
        met["identity_sim_min"], met["identity_sim_mean"] = float(min(sims)), float(np.mean(sims))
        k = int(np.argmin(sims))
        if min(sims) < drift_thr:
            D.append(Defect("D", "identity_drift", "major",
                            f"el aspecto se aleja del fotograma clave (similitud {min(sims):.2f} < {drift_thr})",
                            k / max(1.0, fps / 4), k / max(1.0, fps / 4),
                            "el modelo de vídeo perdió identidad/vestuario/fondo"))
    # paleta de referencia presente
    for rp in ref_paths:
        ref = cv2.imread(str(rp))
        if ref is None:
            continue
        pal = dominant_colors(ref)
        if not pal:
            continue
        mid = frames[len(frames) // 2][1]
        pix = mid.reshape(-1, 3).astype(np.float32)
        missing = [p for p in pal if np.min(np.linalg.norm(pix - p, axis=1)) > palette_thr]
        met.setdefault("palette_missing", 0)
        met["palette_missing"] += len(missing)
        if pal and len(missing) == len(pal):
            D.append(Defect("D", "palette_mismatch", "minor", "ningún color de la referencia aparece en el plano (vestuario/pelo distinto o personaje ausente)", cause="cambio de vestimenta/cabello o personaje desaparecido"))
    return D, met


def check_continuity(prev_video, next_video, embedder: Embedder, fps=8, thr=0.45) -> list[Defect]:
    """E: último fotograma del plano anterior vs primero del siguiente (si comparten escenario)."""
    a = list(iter_frames(prev_video, fps, 320, 180))
    b = next(iter_frames(next_video, fps, 320, 180), None)
    if not a or b is None:
        return []
    s = embedder.sim(a[-1][1], b[1])
    if s < thr:
        return [Defect("E", "continuity_break", "minor", f"salto de continuidad entre planos (similitud {s:.2f} < {thr})", cause="iluminación/escenario/personaje distinto entre planos contiguos")]
    return []
