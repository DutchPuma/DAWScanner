"""Samples vinden, inladen en naar de projectsamplerate brengen."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

_AUDIO_EXTENSIONS = {
    ".wav", ".wave", ".aif", ".aiff", ".flac", ".ogg", ".mp3", ".m4a", ".opus", ".wv",
}


def _normalise(path: str) -> str:
    return path.strip().strip('"').replace("\\", "/")


def _factory_sample(cleaned: str) -> Path | None:
    """Een sample uit FL Studio's eigen bibliotheek, in de installatie op deze computer."""
    try:
        import indexer  # de app; los van de engine is er geen installatie te zoeken
    except ImportError:
        return None
    found = indexer.factory_sample_path(cleaned)
    return Path(found) if found else None


def is_audio_file(path: str | Path) -> bool:
    """Een audiobestand en geen kanaalpreset (.fst) of pluginpreset."""
    return Path(path).suffix.lower() in _AUDIO_EXTENSIONS


def resolve_sample(sample_path: str | None, base_dir: str | Path) -> Path | None:
    """Zoekt een sample uit een FLP: eerst het opgeslagen pad, dan bij het project."""
    if not sample_path:
        return None
    cleaned = _normalise(sample_path)
    if cleaned.casefold().startswith("%flstudiofactorydata%"):
        factory = _factory_sample(cleaned)
        if factory is not None:
            return factory
    candidate = Path(cleaned).expanduser()
    if candidate.is_file():
        return candidate

    base = Path(base_dir)
    name = Path(cleaned).name
    if not name:
        return None

    direct = [
        base / name,
        base / "Samples" / name,
        base / "samples" / name,
        base / "Audio" / name,
    ]
    for path in direct:
        if path.is_file():
            return path

    wanted = name.casefold()
    try:
        searched = 0
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for filename in files:
                searched += 1
                if filename.casefold() == wanted:
                    return Path(root) / filename
                if searched > 8000:
                    return None
    except OSError:
        return None
    return None


def resolve_project_sample(path: str | None, base_dir: str | Path, name: str = "") -> Path | None:
    """Zoekt ook op kanaalnaam wanneer het opgeslagen pad niet bestaat."""
    found = resolve_sample(path, base_dir)
    if found is not None:
        return found
    if not name:
        return None
    base = Path(base_dir)
    for extension in (".wav", ".flac", ".aiff", ".mp3", ".ogg"):
        candidate = base / f"{name}{extension}"
        if candidate.is_file():
            return candidate
    wanted = name.casefold()
    try:
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for filename in files:
                stem = Path(filename).stem.casefold()
                if stem == wanted:
                    return Path(root) / filename
    except OSError:
        return None
    return None


def _read_audio(path: Path) -> tuple[np.ndarray, int]:
    import soundfile as sf

    try:
        data, samplerate = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception:
        from pedalboard.io import AudioFile

        with AudioFile(str(path)) as audio_file:
            data = audio_file.read(audio_file.frames).T.astype(np.float32)
            samplerate = int(audio_file.samplerate)
            if data.ndim == 1:
                data = data[:, None]

    if data.ndim == 1:
        data = data[:, None]
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    return np.nan_to_num(data, copy=False), int(samplerate)


def _resample(data: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate == target_rate or source_rate <= 0 or len(data) == 0:
        return data.astype(np.float32, copy=False)
    duration = len(data) / source_rate
    target_length = max(1, int(round(duration * target_rate)))
    source_index = np.arange(len(data), dtype=np.float64)
    target_index = np.linspace(0.0, len(data) - 1, target_length)
    out = np.empty((target_length, data.shape[1]), dtype=np.float32)
    for channel in range(data.shape[1]):
        out[:, channel] = np.interp(target_index, source_index, data[:, channel])
    return out


class SampleLibrary:
    """Laadt en cachet samples op projectsamplerate."""

    def __init__(self, sample_rate: int = 44100) -> None:
        self.sample_rate = sample_rate
        self._cache: dict[str, np.ndarray] = {}

    def load(self, path: str | Path) -> np.ndarray:
        key = str(path)
        if key in self._cache:
            return self._cache[key]
        data, samplerate = _read_audio(Path(path))
        data = _resample(data, samplerate, self.sample_rate)
        self._cache[key] = data
        return data
