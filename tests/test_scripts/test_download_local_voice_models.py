import os

import pytest

from scripts import download_local_voice_models as voice_download


@pytest.mark.skipif(os.name == "nt", reason="Symlink fixture requires platform support")
def test_prepare_onnx_keeps_external_data_beside_graphs(monkeypatch, tmp_path):
    cache = tmp_path / "cache"
    blob = cache / "external-weight"
    blob.parent.mkdir()
    blob.write_bytes(b"fixture weights")
    snapshots = {}
    for repo, _, required in voice_download.TTS_MODELS:
        snapshot = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / "fixture"
        for name in required:
            file = snapshot / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.symlink_to(blob)
        snapshots[repo] = snapshot

    def cached(repo, *, local_files_only, allow_patterns, token):
        assert local_files_only and allow_patterns and token is False
        return str(snapshots[repo])

    monkeypatch.setattr(voice_download, "snapshot_download", cached)
    output = tmp_path / "output"
    voice_download.prepare_onnx(output, offline=True)
    for repo, _, required in voice_download.TTS_MODELS:
        model = output / "vieneu-docker-cache" / "hub" / snapshots[repo].parent.parent.name
        assert (model / "refs" / "main").read_text() == "fixture"
        for name in required:
            copy = model / "snapshots" / "fixture" / name
            assert not copy.is_symlink()
            assert copy.read_bytes() == b"fixture weights"
