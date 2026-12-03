"""Director cinematográfico IA: historia -> biblia de continuidad -> secuencias -> planos.
Usa un LLM (con validación estricta pydantic + reintentos). Sin LLM configurado falla de forma explícita."""
from __future__ import annotations
import logging
from pydantic import ValidationError
from ..schemas import Bible, Shot

log = logging.getLogger("rt.director")

SYS = ("Eres el director, guionista y diseñador de producción de un estudio de anime. "
       "Respondes SIEMPRE y SOLO con JSON válido, sin comentarios. Sé concreto y visual.")

BIBLE_PROMPT = """Historia del usuario:
\"\"\"{story}\"\"\"

Duración objetivo de la película: ~{minutes} minutos. Idioma de los diálogos: {lang}.
Crea la BIBLIA DE CONTINUIDAD y la estructura narrativa. JSON con esta forma exacta:
{{"title": str, "logline": str, "language": "{lang}", "tone": str,
 "style": "descriptores de estilo visual anime consistentes para todos los prompts (en inglés)",
 "characters": [{{"id": "snake_case", "name": str, "role": str, "age": str, "personality": str,
    "hair": "color y peinado EXACTOS (inglés)", "eyes": "color y forma EXACTOS (inglés)",
    "outfit": "vestuario EXACTO y completo (inglés)", "distinguishing": "marcas/accesorios (inglés)",
    "palette": ["#hexPelo","#hexOjos","#hexRopa"], "voice": "descripción de la voz (edad, timbre, ritmo)"}}],
 "locations": [{{"id": "snake_case", "name": str, "description": "descripción visual exacta (inglés)", "lighting": str}}],
 "sequences": [{{"id": 1, "title": str, "summary": str, "location": "id de location", "characters": ["ids"],
    "music_mood": str, "shots_hint": int}}]}}
Estructura en 3 actos. Cubre TODA la historia. Cada personaje que hable o aparezca debe estar en 'characters'."""

SEQ_PROMPT = """Biblia (resumen): personajes={chars}; localizaciones={locs}.
Secuencia a desarrollar: {seq}
Escribe el guion y divide en planos. JSON:
{{"screenplay": "texto de guion de la secuencia con acotaciones y diálogos",
 "shots": [{{"duration": number (segundos, máximo {maxd}; los planos largos se encadenan), "location": "id", "characters": ["ids presentes"],
   "shot_type": "wide|medium|close-up|extreme close-up|over-the-shoulder|low angle|high angle",
   "camera_move": "static|pan left|pan right|tilt up|tilt down|dolly in|dolly out|tracking|orbit",
   "action": "qué ocurre visualmente, concreto, en inglés",
   "expressions": {{"id_personaje": "expresión"}},
   "dialogue": [{{"character": "id", "line": str, "start": number}}],
   "sfx": ["efectos de sonido en inglés"], "transition_out": "cut|dissolve|fade"}}]}}
Aprox. {hint} planos. Cada plano = UNA toma continua sin cortes. Diálogo breve cabe en la duración."""


class Director:
    def __init__(self, llm, settings):
        self.llm, self.s = llm, settings

    def build_bible(self, story: str, minutes: float = 10, lang: str = "es") -> Bible:
        err = ""
        for _ in range(3):
            data = self.llm.json(SYS, BIBLE_PROMPT.format(story=story, minutes=minutes, lang=lang) + err)
            try:
                b = Bible.model_validate(data)
                ids = {c.id for c in b.characters}
                locs = {l.id for l in b.locations}
                if not ids or not locs or not b.sequences:
                    raise ValueError("faltan personajes, localizaciones o secuencias")
                for sq in b.sequences:
                    sq.characters = [c for c in sq.characters if c in ids]
                return b
            except (ValidationError, ValueError) as e:
                err = f"\n\nTu JSON anterior era inválido: {str(e)[:400]}. Corrígelo."
        raise RuntimeError("No se pudo generar una biblia válida")

    def plan_sequence(self, bible: Bible, seq) -> tuple[str, list[Shot]]:
        chars = {c.id: c.name for c in bible.characters}
        locs = {l.id: l.name for l in bible.locations}
        err = ""
        for _ in range(3):
            data = self.llm.json(SYS, SEQ_PROMPT.format(chars=chars, locs=locs, seq=seq.model_dump_json(),
                                                        maxd=self.s.max_shot_seconds, hint=seq.shots_hint) + err)
            try:
                shots = self._validate(bible, seq.id, data.get("shots", []))
                return data.get("screenplay", ""), shots
            except (ValidationError, ValueError, AttributeError) as e:
                err = f"\n\nTu JSON anterior era inválido: {str(e)[:400]}. Corrígelo."
        raise RuntimeError(f"No se pudo planificar la secuencia {seq.id}")

    def _validate(self, bible: Bible, seq_id: int, raw: list) -> list[Shot]:
        ids = {c.id for c in bible.characters}
        locs = {l.id for l in bible.locations}
        out = []
        for i, r in enumerate(raw, 1):
            s = Shot.model_validate({**r, "seq": seq_id, "ord": i})
            if s.location not in locs:
                raise ValueError(f"localización desconocida '{s.location}' en plano {i}")
            s.characters = [c for c in s.characters if c in ids]
            s.dialogue = [d for d in s.dialogue if d.character in ids]
            s.duration = max(1.0, min(float(s.duration), self.s.max_shot_seconds))
            s.id = f"S{seq_id:02d}_{i:03d}"
            out.append(s)
        if not out:
            raise ValueError("secuencia sin planos")
        return out
