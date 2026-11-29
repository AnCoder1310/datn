"""Offline speech models and the loopback dialogue adapter used by practice calls."""

import asyncio
import importlib.util
import io
import logging
import shutil
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from src.services.realtime_roleplay import RealtimeError

OLLAMA_URL = "http://127.0.0.1:11434"
SAMPLE_RATE = 16_000
MAX_SECONDS = 25
MAX_WAV_BYTES = 48_000 * 2 * MAX_SECONDS + 4096
ACCENTS = ("north", "central", "south")
logger = logging.getLogger(__name__)


def _closed_schema(value):
    if isinstance(value, dict):
        if "properties" in value:
            value["additionalProperties"] = False
        for child in value.values():
            _closed_schema(child)
    elif isinstance(value, list):
        for child in value:
            _closed_schema(child)
    return value


class LocalDialogue:
    """Expose Ollama's JSON-schema chat through the existing roleplay adapter."""

    structured_timeout = 45.0

    def __init__(self, model):
        self.model = model

    async def available(self):
        async with httpx.AsyncClient(base_url=OLLAMA_URL, timeout=2, trust_env=False) as client:
            response = await client.get("/api/tags")
            response.raise_for_status()
            return any(item["name"] == self.model for item in response.json()["models"])

    def with_structured_output(self, schema):
        customer = schema.__name__ in {"CustomerModelOutput", "VoiceCustomerModelOutput"}
        instruction = (
            "Trả lời bằng tiếng Việt với vai trò khách hàng trong tối đa hai câu ngắn. "
            "Chỉ dùng các dữ kiện đã được nói ra. Không đưa con số về giá, quãng đường, "
            "dung lượng pin, công suất, khuyến mãi hoặc thông số kỹ thuật vào lời đáp. "
            "Dựa vào customer_emotion cho sắc thái lời khách. Có thể đề xuất emotion_proposal "
            "kèm lý do ngắn khi có căn cứ. Không ghi nhãn cảm xúc hoặc hiệu ứng vào reply."
            if customer else
            "Chỉ trả JSON ngắn theo schema. Giữ tối đa ba mục liên quan trong mỗi danh sách. "
            "Bỏ qua trường không có tín hiệu. Chép nguyên văn đoạn ngắn nếu ghi nhận một tuyên bố thực tế."
        )

        async def invoke(messages):
            conversation = [
                {"role": role, "content": message.content}
                for role, message in zip(("system", "user"), messages, strict=True)
            ]
            conversation[0]["content"] += "\n\n" + instruction
            async with httpx.AsyncClient(base_url=OLLAMA_URL, timeout=43, trust_env=False) as client:
                response = await client.post("/api/chat", json={
                    "model": self.model,
                    "messages": conversation,
                    "stream": False,
                    "format": _closed_schema(schema.model_json_schema()),
                    "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 256 if customer else 384},
                })
                response.raise_for_status()
            return schema.model_validate_json(response.json()["message"]["content"])

        from langchain_core.runnables import RunnableLambda

        return RunnableLambda(invoke)


class LocalVoiceModels:
    def __init__(self, model_dir: str, dialogue: LocalDialogue):
        directory = Path(model_dir)
        self.directory = directory if directory.is_absolute() else Path(__file__).resolve().parents[2] / directory
        self.accent_dir = self.directory / "accent"
        self.whisper_dir = self.directory / "whisper"
        self.dialogue = dialogue
        self.whisper = None
        self.accent_model = None
        self.inference = asyncio.Semaphore(1)
        say = shutil.which("say")
        self.espeak = shutil.which("espeak-ng")
        self.speech_command = (
            [say, "-v", "Linh", "--data-format", "LEI16@22050", "-f", "-", "-o"] if say
            else [self.espeak, "-v", "vi", "--stdin", "-w"] if self.espeak
            else None
        )

    async def unavailable_reason(self):
        assets = (
            self.accent_dir / "model.safetensors", self.accent_dir / "config.json",
            self.accent_dir / "preprocessor_config.json", self.whisper_dir / "model.bin",
            self.whisper_dir / "config.json", self.whisper_dir / "tokenizer.json",
        )
        if not all(path.is_file() for path in assets) or not all(
            importlib.util.find_spec(module) for module in ("torch", "transformers", "faster_whisper")
        ):
            return "Máy chủ chưa cài đủ model nhận dạng tiếng Việt cho gọi thoại cục bộ."
        try:
            if await self.dialogue.available():
                return None
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        return "Ollama hoặc model hội thoại cục bộ chưa sẵn sàng."

    async def recognize(self, audio: bytes):
        # Shield the CPU task so cancellation cannot free the shared inference slot early.
        async with self.inference:
            task = asyncio.create_task(asyncio.to_thread(self._recognize, audio))
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                await asyncio.gather(task, return_exceptions=True)
                raise

    def _recognize(self, audio):
        import numpy as np
        from faster_whisper import WhisperModel
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, collect_chunks, get_speech_timestamps

        try:
            with wave.open(io.BytesIO(audio), "rb") as wav:
                rate = wav.getframerate()
                frames = wav.getnframes()
                if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or not 8000 <= rate <= 48000
                        or frames > rate * MAX_SECONDS or len(wav.readframes(frames)) != frames * 2):
                    raise ValueError("invalid PCM format")
            samples = decode_audio(io.BytesIO(audio), sampling_rate=SAMPLE_RATE)
        except (EOFError, OSError, ValueError, wave.Error) as exc:
            raise RealtimeError("voice_invalid_audio", "Âm thanh cuộc gọi không hợp lệ.") from exc

        peak = float(np.max(np.abs(samples), initial=0))
        if 0.001 <= peak < 0.2:
            samples *= min(5, 0.2 / peak)
        speech_ranges = get_speech_timestamps(samples, VadOptions(
            threshold=0.35, min_speech_duration_ms=140, min_silence_duration_ms=400, speech_pad_ms=100,
        ))
        voiced = sum(span["end"] - span["start"] for span in speech_ranges)
        if voiced < SAMPLE_RATE * 0.14:
            raise RealtimeError("voice_empty_transcript", "Chưa nghe rõ lời nói. Bạn hãy thử nói lại.")

        if self.whisper is None:
            self.whisper = WhisperModel(str(self.whisper_dir), device="cpu", compute_type="int8", local_files_only=True)
        segments, _ = self.whisper.transcribe(
            samples, language="vi", beam_size=3, condition_on_previous_text=False,
            hotwords="VinFast, VF 3, VF 5, VF 6, VF 7, VF 8, VF 9, trạm sạc, pin, lái thử",
        )
        transcript = " ".join(segment.text.strip() for segment in segments if segment.avg_logprob >= -1.0).strip()
        if not transcript:
            raise RealtimeError("voice_empty_transcript", "Chưa nghe rõ lời nói. Bạn hãy thử nói lại.")

        scores = None
        if voiced >= SAMPLE_RATE * 2 and np.max(np.abs(samples)) < 0.999:
            chunks, _ = collect_chunks(samples, speech_ranges)
            try:
                scores = self._accent(np.concatenate(chunks)[: 12 * SAMPLE_RATE])
            except (ImportError, OSError, RuntimeError, ValueError) as exc:
                logger.warning("Local accent inference failed type=%s", type(exc).__name__)
        return transcript, scores

    def _accent(self, samples):
        import torch
        from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

        if self.accent_model is None:
            extractor = AutoFeatureExtractor.from_pretrained(self.accent_dir, local_files_only=True)
            model = AutoModelForAudioClassification.from_pretrained(
                self.accent_dir, local_files_only=True, use_safetensors=True
            ).eval()
            if tuple(model.config.id2label[index].lower() for index in range(len(ACCENTS))) != ACCENTS:
                raise ValueError("Unexpected local accent labels")
            self.accent_model = (extractor, model)
        extractor, model = self.accent_model
        inputs = extractor(samples, sampling_rate=SAMPLE_RATE, return_tensors="pt")
        with torch.inference_mode():
            probabilities = model(**inputs).logits.softmax(dim=-1)[0].tolist()
        return dict(zip(ACCENTS, probabilities, strict=True))

    async def speak(self, text: str, *, gender: str = "female"):
        command = (
            [self.espeak, "-v", "vi+m3" if gender == "male" else "vi+f3", "--stdin", "-w"]
            if self.espeak else self.speech_command
        )
        if not command:
            raise OSError("System Vietnamese speech is unavailable")
        with TemporaryDirectory(prefix="practice-speech-") as directory:
            output = Path(directory) / "reply.wav"
            process = await asyncio.create_subprocess_exec(
                *command, str(output), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(process.communicate(text.encode()), timeout=15)
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            if process.returncode != 0 or not output.is_file() or output.stat().st_size <= 44:
                raise OSError("Local Vietnamese TTS produced no speech")
            return output.read_bytes()
