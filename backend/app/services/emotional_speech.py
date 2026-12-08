"""VieNeu v3 Turbo streaming adapter for local practice calls."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import aclosing

from anyio import CancelScope

from backend.app.agents.roleplay.voice_emotion import VoiceEmotion
from backend.app.agents.roleplay.voice_selector import DEFAULT_SPEAKER, FEMALE_SPEAKER, Speaker
from backend.app.services.voice import VoiceGender

logger = logging.getLogger(__name__)
SAMPLE_RATE = 48_000


def synthesis_text(text: str, emotion: VoiceEmotion) -> str:
    # Only add phonemes implemented by the SDK. Keep uncued responses natural.
    clean = re.sub(r"\[(?:cười|thở dài|hắng giọng)\]", "", text, flags=re.IGNORECASE).strip()
    if emotion.intensity < 0.45 or not emotion.emit_cue:
        return clean
    cue = {"happy": "[cười]", "skeptical": "[thở dài]", "frustrated": "[thở dài]"}.get(emotion.current_emotion)
    return f"{cue} {clean}" if cue else clean


def _mp3_chunks(chunks):
    import av
    import numpy as np

    encoder = av.CodecContext.create("libmp3lame", "w")
    encoder.sample_rate = SAMPLE_RATE
    encoder.layout = "mono"
    encoder.format = "fltp"
    encoder.bit_rate = 96_000
    encoder.open()
    for samples in chunks:
        array = np.asarray(samples, dtype=np.float32).reshape(1, -1)
        if not array.size:
            continue
        frame = av.AudioFrame.from_ndarray(np.clip(array, -1, 1), format="fltp", layout="mono")
        frame.sample_rate = SAMPLE_RATE
        for packet in encoder.encode(frame):
            yield bytes(packet)
    for packet in encoder.encode(None):
        yield bytes(packet)


async def _mp3_stream(chunks, cancelled: asyncio.Event):
    encoded = _mp3_chunks(chunks)
    try:
        while not cancelled.is_set():
            step = asyncio.create_task(asyncio.to_thread(next, encoded, None))
            try:
                packet = await asyncio.shield(step)
            except asyncio.CancelledError:
                # ASGI disconnects can cancel every await until coroutine cleanup exits.
                with CancelScope(shield=True):
                    await asyncio.gather(step, return_exceptions=True)
                raise
            if packet is None or cancelled.is_set():
                break
            yield packet
    finally:
        encoded.close()
        if hasattr(chunks, "close"):
            chunks.close()


class EmotionalSpeech:
    def __init__(self, fallback, *, use_vieneu: bool = True, threads: int = 4):
        self.fallback = fallback
        self.use_vieneu = use_vieneu
        self.threads = threads
        self.model = None
        self.warming = None
        self.queue = asyncio.Lock()

    def start(self):
        if self.use_vieneu and self.warming is None:
            self.warming = asyncio.create_task(self._warm())

    async def _warm(self):
        try:
            self.model = await asyncio.to_thread(self._load)
            logger.info("VieNeu TTS ready in CPU ONNX mode")
        except Exception as exc:
            logger.warning("VieNeu TTS unavailable; using system speech when installed type=%s", type(exc).__name__)

    def _load(self):
        from vieneu import Vieneu

        model = Vieneu(backend="onnx", device="cpu", precision="fp32", threads=self.threads)
        presets = {voice_id: label for label, voice_id in model.list_preset_voices()}
        for speaker, gender in ((DEFAULT_SPEAKER, "Nam"), (FEMALE_SPEAKER, "Nữ")):
            if f"— {gender} ·" not in presets.get(speaker.name, ""):
                raise ValueError(f"Missing verified VieNeu preset: {speaker.name}")
        return model

    async def synthesize(self, text: str, gender: VoiceGender) -> bytes:
        speaker = FEMALE_SPEAKER if gender == "female" else DEFAULT_SPEAKER
        async with aclosing(self.stream(text, speaker, VoiceEmotion(), asyncio.Event())) as stream:
            return b"".join([packet async for packet in stream])

    async def stream(
        self, text: str, speaker: Speaker, emotion: VoiceEmotion, cancelled: asyncio.Event,
    ) -> AsyncIterator[bytes]:
        if cancelled.is_set():
            return
        async with self.queue:
            if cancelled.is_set():
                return
            model = self.model
            if model is not None:
                emitted = False
                try:
                    chunks = model.infer_stream(synthesis_text(text, emotion), voice=speaker.name)
                    async with aclosing(_mp3_stream(chunks, cancelled)) as stream:
                        async for packet in stream:
                            emitted = True
                            yield packet
                except Exception as exc:
                    logger.warning("VieNeu speech generation failed type=%s", type(exc).__name__)
                    if emitted:
                        raise
                else:
                    if emitted:
                        return

            if cancelled.is_set():
                return
            import io

            from faster_whisper.audio import decode_audio

            wav = await self.fallback(text, gender=speaker.gender)
            samples = await asyncio.to_thread(decode_audio, io.BytesIO(wav), sampling_rate=SAMPLE_RATE)
            async with aclosing(_mp3_stream(iter((samples,)), cancelled)) as stream:
                async for packet in stream:
                    yield packet
