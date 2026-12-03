from __future__ import annotations
from pydantic import BaseModel, Field, field_validator


class Character(BaseModel):
    id: str
    name: str
    role: str = ""
    age: str = ""
    personality: str = ""
    hair: str
    eyes: str
    outfit: str
    distinguishing: str = ""
    palette: list[str] = Field(default_factory=list)   # hex: pelo, ojos, ropa principal
    voice: str = ""                                    # descripción de voz para TTS
    expressions: list[str] = Field(default_factory=lambda: ["neutral", "happy", "angry", "sad", "surprised"])
    poses: list[str] = Field(default_factory=lambda: ["standing front", "side view", "back view", "action pose"])

    @property
    def canonical(self) -> str:
        """Descripción exacta e inmutable, repetida literalmente en todos los prompts."""
        parts = [f"{self.hair} hair", f"{self.eyes} eyes", f"wearing {self.outfit}"]
        if self.distinguishing:
            parts.append(self.distinguishing)
        return f"{self.name} ({self.age}), " + ", ".join(parts)


class Location(BaseModel):
    id: str
    name: str
    description: str
    lighting: str = "natural daylight"


class Dialogue(BaseModel):
    character: str
    line: str
    start: float = 0.0


class Shot(BaseModel):
    id: str = ""
    seq: int = 1
    ord: int = 1
    duration: float = 4.0
    location: str
    characters: list[str] = Field(default_factory=list)
    shot_type: str = "medium shot"
    camera_move: str = "static"
    action: str
    expressions: dict[str, str] = Field(default_factory=dict)
    dialogue: list[Dialogue] = Field(default_factory=list)
    sfx: list[str] = Field(default_factory=list)
    transition_out: str = "cut"          # cut | dissolve | fade

    @field_validator("transition_out")
    @classmethod
    def _t(cls, v):
        return v if v in ("cut", "dissolve", "fade") else "cut"


class SequenceOutline(BaseModel):
    id: int
    title: str
    summary: str
    location: str = ""
    characters: list[str] = Field(default_factory=list)
    music_mood: str = ""
    shots_hint: int = 6


class Bible(BaseModel):
    title: str
    logline: str = ""
    language: str = "es"
    tone: str = ""
    style: str = "anime, cinematic, detailed, high quality"
    characters: list[Character]
    locations: list[Location]
    sequences: list[SequenceOutline]
