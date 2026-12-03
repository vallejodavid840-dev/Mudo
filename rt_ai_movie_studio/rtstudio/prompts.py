"""Motor de prompts: textos especializados con la descripción canónica de cada personaje
repetida literalmente (consistencia) + negativos estándar."""
from __future__ import annotations
from .schemas import Bible, Character, Shot

NEG_IMAGE = ("lowres, bad anatomy, bad hands, extra fingers, missing fingers, deformed face, asymmetrical eyes, "
             "cross-eyed, extra limbs, fused limbs, blurry, jpeg artifacts, watermark, text, signature, cropped")
NEG_VIDEO = ("deformed face, changing face, changing clothes, extra fingers, extra limbs, duplicate character, "
             "flicker, glitch, morphing, scene cut, blur, distorted anatomy, text, watermark")


def char_by_id(b: Bible, cid: str) -> Character | None:
    return next((c for c in b.characters if c.id == cid), None)


def character_prompts(b: Bible, c: Character) -> list[dict]:
    """Hoja de referencia + poses + expresiones (un trabajo de imagen por entrada)."""
    base = f"{b.style}, character reference sheet, {c.canonical}, plain light grey background, full body"
    out = [{"variant": "sheet", "prompt": f"{base}, turnaround front side back, model sheet"}]
    for pz in c.poses:
        out.append({"variant": f"pose:{pz}", "prompt": f"{b.style}, {c.canonical}, {pz}, plain light grey background, full body"})
    for ex in c.expressions:
        out.append({"variant": f"expr:{ex}", "prompt": f"{b.style}, {c.canonical}, {ex} expression, face close-up, plain light grey background"})
    return [o | {"negative": NEG_IMAGE, "subject": c.id} for o in out]


def location_prompt(b: Bible, loc) -> dict:
    return {"prompt": f"{b.style}, background art, {loc.description}, {loc.lighting}, no people, wide establishing shot",
            "negative": NEG_IMAGE + ", people, characters", "subject": loc.id}


def keyframe_prompt(b: Bible, sh: Shot) -> dict:
    who = [char_by_id(b, c) for c in sh.characters]
    who = [c for c in who if c]
    loc = next((l for l in b.locations if l.id == sh.location), None)
    chars = "; ".join(f"{c.canonical}" + (f", {sh.expressions[c.id]} expression" if c.id in sh.expressions else "") for c in who)
    parts = [b.style, sh.shot_type, chars, sh.action]
    if loc:
        parts += [loc.description, loc.lighting]
    return {"prompt": ", ".join(p for p in parts if p), "negative": NEG_IMAGE, "subject": sh.id}


def video_prompt(b: Bible, sh: Shot, strengthen: int = 0) -> dict:
    who = [char_by_id(b, c) for c in sh.characters]
    names = ", ".join(c.name for c in who if c)
    cam = "static camera" if sh.camera_move in ("static", "") else f"camera: {sh.camera_move}"
    p = f"{b.style}, {sh.shot_type}, {sh.action}, {cam}"
    neg = NEG_VIDEO
    if strengthen >= 1:   # escalada de reparación
        p += f", consistent character design{(' of ' + names) if names else ''}, stable lighting, smooth natural motion"
    if strengthen >= 2:
        p += ", single continuous shot, no cuts, minimal camera movement, slow gentle motion"
        neg += ", fast motion, camera shake, morphing, melting"
    return {"prompt": p, "negative": neg}


def tts_prompt(b: Bible, cid: str, line: str) -> dict:
    c = char_by_id(b, cid)
    return {"text": line, "voice": (c.voice if c else ""), "speaker": cid, "language": b.language}
