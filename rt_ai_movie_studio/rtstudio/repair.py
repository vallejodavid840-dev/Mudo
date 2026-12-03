"""Motor de reparación: traduce defectos -> plan de corrección con escalada por intento.
Sólo se regenera el recurso defectuoso; lo aprobado nunca se toca."""
from __future__ import annotations
from dataclasses import dataclass, field

AUDIO_CODES = {"audio_unreadable", "audio_empty", "audio_silent", "audio_clipping", "late_speech_onset", "dialogue_overruns_shot"}
IDENTITY_CODES = {"identity_drift", "palette_mismatch", "identity_change", "outfit_change", "hair_change", "face_deformed",
                  "eyes_wrong", "duplicate_character", "character_missing"}
BODY_CODES = {"anatomy_defect", "extra_fingers", "limb_deformed", "object_clipping", "physics_error", "hit_not_connecting", "impossible_motion"}
CUT_CODES = {"unintended_cut", "scene_changed", "object_popping"}
MOTION_CODES = {"flicker", "glitch", "motion_spike", "visual_artifact", "blur_burst", "blurry", "lighting_error"}


@dataclass
class RepairPlan:
    target: str                      # "video" | "audio"
    attempt: int
    strengthen: int = 0
    new_seed: bool = True
    regen_keyframe: bool = False
    reduce_motion: bool = False
    shorten: bool = False
    extra_negative: str = ""
    causes: list = field(default_factory=list)
    audio_fix: str = ""


def plan_repair(defects: list[dict], attempt: int) -> list[RepairPlan]:
    """attempt: 1 = primera reparación. Escalada: semilla -> prompt reforzado -> keyframe nuevo + menos movimiento."""
    codes = {d["code"] for d in defects if d["severity"] in ("major", "critical")}
    plans: list[RepairPlan] = []
    if codes & AUDIO_CODES:
        fix = "acortar línea / bajar ganancia" if codes & {"dialogue_overruns_shot", "audio_clipping"} else "regenerar audio"
        plans.append(RepairPlan("audio", attempt, audio_fix=fix, causes=sorted(codes & AUDIO_CODES)))
    vcodes = codes - AUDIO_CODES
    if vcodes:
        p = RepairPlan("video", attempt, strengthen=min(attempt, 2), causes=sorted(vcodes))
        if attempt >= 3:
            p.regen_keyframe = True; p.reduce_motion = True; p.shorten = True
        if vcodes & IDENTITY_CODES:
            p.extra_negative += ", different hairstyle, different outfit, different face"
            p.strengthen = max(p.strengthen, 1)
            if attempt >= 2: p.regen_keyframe = True
        if vcodes & BODY_CODES:
            p.extra_negative += ", bad hands, extra fingers, deformed limbs"
            if attempt >= 2: p.reduce_motion = True
        if vcodes & CUT_CODES:
            p.strengthen = 2
        if vcodes & MOTION_CODES and attempt >= 2:
            p.reduce_motion = True
        plans.append(p)
    return plans
