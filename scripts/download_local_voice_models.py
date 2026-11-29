"""Download the pinned public checkpoints for local calls without credentials."""

import os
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


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tts", action="store_true", help="Also populate the VieNeu v3 Turbo CPU cache.")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    directory = root / os.environ.get("LOCAL_VOICE_MODELS_DIR", "data/voice-models")
    for repo, revision, folder, files in MODELS:
        snapshot_download(repo, revision=revision, local_dir=directory / folder, allow_patterns=files, token=False)
    if args.tts:
        from vieneu import Vieneu

        Vieneu(backend="onnx", device="cpu", precision="fp32", threads=4)


if __name__ == "__main__":
    main()
