"""Inspección MULTIMODAL (nivel B/D avanzado): un modelo con visión revisa fotogramas muestreados junto a las
referencias oficiales para detectar defectos que la visión clásica no ve (rostros/ojos/manos/anatomía/física)."""
from __future__ import annotations
from pathlib import Path
import tempfile
from .media import extract_frame, probe
from .types import Defect

TAXONOMY = ("rostro deformado, ojos incorrectos, cambio de identidad, cambio de vestimenta, cabello diferente, "
            "anatomía defectuosa, dedos adicionales/faltantes, extremidades deformadas, movimiento imposible, "
            "objetos que aparecen/desaparecen, personaje duplicado, personaje desaparecido, error de física, "
            "golpe que no conecta, objeto que atraviesa un cuerpo, cambio de escenario involuntario, "
            "error de iluminación, artefactos visuales, texto/marcas de agua")
CODES = {"face": "face_deformed", "eyes": "eyes_wrong", "identity": "identity_change", "outfit": "outfit_change",
         "hair": "hair_change", "anatomy": "anatomy_defect", "fingers": "extra_fingers", "limbs": "limb_deformed",
         "motion": "impossible_motion", "objects": "object_popping", "duplicate": "duplicate_character",
         "missing": "character_missing", "physics": "physics_error", "hit": "hit_not_connecting",
         "clipping": "object_clipping", "scene": "scene_changed", "lighting": "lighting_error",
         "artifact": "visual_artifact"}


def inspect(llm, video: Path, refs: list[Path], shot_desc: str, n_frames=6, fps_hint=None) -> list[Defect]:
    dur = float(probe(video)["format"]["duration"])
    tmp = Path(tempfile.mkdtemp(prefix="vlm_"))
    times = [dur * (i + 0.5) / n_frames for i in range(n_frames)]
    frames = [extract_frame(video, t, tmp / f"f{i}.jpg") for i, t in enumerate(times)]
    imgs = [*refs[:3], *frames]
    prompt = (f"Las primeras {len(refs[:3])} imágenes son las REFERENCIAS OFICIALES de los personajes; las siguientes "
              f"{len(frames)} son fotogramas consecutivos (t={', '.join(f'{t:.1f}s' for t in times)}) de un plano de anime.\n"
              f"Descripción prevista del plano: {shot_desc}\n"
              f"Inspecciona con rigor, incluso defectos pequeños. Busca: {TAXONOMY}.\n"
              'Responde SOLO JSON: {"defects":[{"type":"face|eyes|identity|outfit|hair|anatomy|fingers|limbs|motion|objects|'
              'duplicate|missing|physics|hit|clipping|scene|lighting|artifact","severity":"minor|major|critical","t":segundos,'
              '"description":"qué está mal","confidence":0-1}]}. Lista vacía si todo está correcto. No inventes defectos.')
    data = llm.json("Eres un supervisor de control de calidad de animación extremadamente meticuloso y honesto.", prompt, imgs, 2000)
    out = []
    for d in data.get("defects", []):
        if float(d.get("confidence", 0)) < 0.5:
            continue
        sev = d.get("severity", "minor")
        out.append(Defect("D", CODES.get(d.get("type"), "visual_artifact"), sev if sev in ("minor", "major", "critical") else "minor",
                          f"[VLM] {d.get('description', '')}", d.get("t"), d.get("t"), "detectado por inspección multimodal"))
    return out
