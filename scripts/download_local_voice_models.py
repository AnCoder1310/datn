"""Download the pinned public checkpoints for local calls without credentials."""

import os
import shutil
from argparse import ArgumentParser
from pathlib import Path

from huggingface_hub import snapshot_download

MODELS = (
    (
        "thangquang09/wav2vec2-base-vi-accent-classification",
        "5fad80e3c5cb67dd0e9880a63868de39aab00069",
        "accent",
        ("config.json", "preprocessor_config.json", "model.safetensors", "README.md"),
    ),
    (
        "Systran/faster-whisper-small",
        "536b0662742c02347bc0e980a01041f333bce120",
        "whisper",
        ("config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json", "README.md"),
    ),
)
TTS_MODELS = (
    ("pnnbao-ump/VieNeu-TTS-v3-Turbo", ("onnx_update/*", "config.json", "voices_v3_turbo.json", "denoiser.onnx"),
     ("onnx_update/vieneu_prefill.onnx", "onnx_update/vieneu_backbone_shared.data")),
    ("OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX", ("*.onnx", "*.data", "*.json"),
     ("moss_audio_tokenizer_decode_full.onnx", "moss_audio_tokenizer_decode_shared.data")),
)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tts", action="store_true", help="Also populate the VieNeu v3 Turbo CPU cache.")
    parser.add_argument("--prepare-tts-cache", action="store_true", help="Copy cached VieNeu graphs for Docker.")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    directory = root / os.environ.get("LOCAL_VOICE_MODELS_DIR", "data/voice-models")
    if args.prepare_tts_cache:
        prepare_onnx(directory, offline=True)
        return
    for repo, revision, folder, files in MODELS:
        snapshot_download(repo, revision=revision, local_dir=directory / folder, allow_patterns=files, token=False)
    if args.tts:
        prepare_onnx(directory, offline=False)


def prepare_onnx(directory: Path, *, offline: bool):
    # ONNX Runtime requires the external tensors and the graph to resolve
    # within the same directory. Hugging Face snapshots can link into separate blobs.
    for repo, patterns, required in TTS_MODELS:
        snapshot = Path(snapshot_download(repo, local_files_only=offline, allow_patterns=patterns, token=False))
        if any(not (snapshot / filename).is_file() for filename in required):
            raise FileNotFoundError("VieNeu ONNX cache is incomplete. Download the Voice assets first.")
        target = directory / "vieneu-docker-cache" / "hub" / snapshot.parent.parent.name
        shutil.copytree(snapshot, target / "snapshots" / snapshot.name, dirs_exist_ok=True)
        (target / "refs").mkdir(exist_ok=True)
        (target / "refs" / "main").write_text(snapshot.name, encoding="ascii")


if __name__ == "__main__":
    main()
