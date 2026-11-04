"""WAV-export van de mastermix en losse insert-stems."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from .model import Song
from .render import RenderResult, balance_gains, fader_gain

DEFAULT_SUBTYPE = "PCM_24"
Progress = Callable[[int, str], None]
_INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_filename(name: str, fallback: str = "Naamloos") -> str:
    """Maakt een bestandsnaam die op Linux, macOS en Windows werkt."""
    cleaned = _INVALID_FILENAME.sub("_", str(name or "")).strip().strip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return fallback
    return cleaned[:96].rstrip(" .") or fallback


@dataclass(frozen=True)
class StemTarget:
    iid: int
    name: str
    path: Path
    left: float
    right: float


@dataclass
class ExportPlan:
    mix_path: Path
    stems: list[StemTarget] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def paths(self) -> list[Path]:
        return [self.mix_path, *(target.path for target in self.stems)]


@dataclass
class ExportReport:
    mix_path: Path
    stem_paths: list[Path]
    skipped: list[str]
    notes: list[str]
    sample_rate: int

    @property
    def files(self) -> list[Path]:
        return [self.mix_path, *self.stem_paths]

    @property
    def total_bytes(self) -> int:
        total = 0
        for path in self.files:
            try:
                total += path.stat().st_size
            except OSError:
                continue
        return total


def _wav_path(path: Path) -> Path:
    if path.suffix.casefold() == ".wav":
        return path
    return Path(f"{path}.wav")


def build_plan(
    song: Song,
    result: RenderResult,
    destination: str | Path,
    include_stems: bool,
) -> ExportPlan:
    """Bepaalt welke bestanden er geschreven worden, zonder al te schrijven."""
    raw = str(destination).strip()
    if not raw:
        raise ValueError("Choose a file or folder for the export.")
    destination = Path(raw).expanduser()
    title = safe_filename(song.title or Path(song.path).stem or "mix")

    if include_stems:
        if destination.exists() and destination.is_file():
            raise ValueError("Choose a folder for the stems, not an existing file.")
        directory = destination
        mix_path = directory / f"{title}.wav"
    elif destination.exists() and destination.is_dir():
        mix_path = destination / f"{title}.wav"
    else:
        mix_path = _wav_path(destination)

    plan = ExportPlan(mix_path=mix_path)
    if not include_stems:
        return plan

    if not result.stems or not any(iid != 0 for iid in result.stems):
        plan.notes.append(
            "No separate stems available; only the master mix is written."
        )
        return plan

    any_solo = any(insert.solo for insert in song.inserts if not insert.is_master)
    used_names = {mix_path.stem.casefold()}
    for iid in sorted(result.stems):
        if iid == 0:
            continue
        insert = song.insert(iid)
        name = insert.name if insert is not None and insert.name else f"Insert {iid}"
        if insert is None or not insert.enabled or (any_solo and not insert.solo):
            plan.skipped.append(name)
            continue
        gain = fader_gain(insert.volume)
        if gain <= 0 or result.stems[iid].size == 0:
            plan.skipped.append(name)
            continue

        base = safe_filename(name, f"Insert {iid}")
        stem_name = base
        counter = 2
        while stem_name.casefold() in used_names:
            stem_name = f"{base} {counter}"
            counter += 1
        used_names.add(stem_name.casefold())
        left, right = balance_gains(insert.pan)
        plan.stems.append(
            StemTarget(
                iid=iid,
                name=stem_name,
                path=directory / f"{stem_name}.wav",
                left=gain * left,
                right=gain * right,
            )
        )

    if not plan.stems and plan.skipped:
        plan.notes.append(
            "Every insert is muted, soloed out or at -inf; no separate stems were written."
        )
    return plan


def _stereo(audio: np.ndarray, copy: bool) -> np.ndarray:
    data = np.array(audio, dtype=np.float32, copy=copy)
    if data.ndim == 1:
        data = np.column_stack([data, data])
    if data.ndim != 2:
        return np.zeros((0, 2), dtype=np.float32)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    return np.nan_to_num(data, copy=False)


def _write_wav(path: Path, audio: np.ndarray, sample_rate: int, subtype: str) -> None:
    data = _stereo(audio, copy=True)
    np.clip(data, -1.0, 1.0, out=data)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), data, sample_rate, subtype=subtype, format="WAV")


def write_plan(
    plan: ExportPlan,
    result: RenderResult,
    progress: Progress | None = None,
    subtype: str = DEFAULT_SUBTYPE,
) -> ExportReport:
    """Schrijft de mastermix en de geplande stems naar WAV."""
    steps = 1 + len(plan.stems)
    done = 0
    if progress is not None:
        progress(0, "Mastermix schrijven...")
    _write_wav(plan.mix_path, result.mix, result.sample_rate, subtype)
    done += 1
    if progress is not None:
        progress(int(100 * done / steps), "Mastermix geschreven")

    stem_paths: list[Path] = []
    for target in plan.stems:
        if progress is not None:
            progress(int(100 * done / steps), f"Stem schrijven: {target.name}...")
        stem = _stereo(result.stems[target.iid], copy=True)
        stem[:, 0] *= target.left
        stem[:, 1] *= target.right
        np.clip(stem, -1.0, 1.0, out=stem)
        _write_wav(target.path, stem, result.sample_rate, subtype)
        stem_paths.append(target.path)
        done += 1
        if progress is not None:
            progress(int(100 * done / steps), f"Stem geschreven: {target.name}")

    if progress is not None:
        progress(100, "Done")
    return ExportReport(
        mix_path=plan.mix_path,
        stem_paths=stem_paths,
        skipped=list(plan.skipped),
        notes=list(plan.notes),
        sample_rate=result.sample_rate,
    )


def export_audio(
    song: Song,
    result: RenderResult,
    destination: str | Path,
    include_stems: bool = False,
    progress: Progress | None = None,
    subtype: str = DEFAULT_SUBTYPE,
) -> ExportReport:
    """Schrijft in één keer een mastermix of een mix met losse stems."""
    plan = build_plan(song, result, destination, include_stems)
    return write_plan(plan, result, progress, subtype)
