"""Pick a fixed, licensed preset using the scenario's persona."""

from dataclasses import dataclass
from typing import Literal

VoiceGender = Literal["male", "female"]


@dataclass(frozen=True)
class Speaker:
    name: str
    gender: VoiceGender


DEFAULT_SPEAKER = Speaker("Minh Quân", "male")
FEMALE_SPEAKER = Speaker("Đoan Trang", "female")


def persona_gender(persona: dict) -> VoiceGender | None:
    for key in ("voice_gender", "gender"):
        if key in persona:
            value = str(persona[key]).strip().casefold()
            return value if value in {"male", "female"} else None
    # Existing scenarios encode this through their customer's Vietnamese title.
    name = str(persona.get("name", "")).strip().casefold()
    title = name.split(" ", 1)[0]
    if title in {"anh", "ông", "chú"}:
        return "male"
    if title in {"chị", "cô", "bà"}:
        return "female"
    return None


def select_speaker(persona: dict) -> Speaker:
    return FEMALE_SPEAKER if persona_gender(persona) == "female" else DEFAULT_SPEAKER
