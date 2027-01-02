"""Small local previews of images and videos, made with ffmpeg. The caller checks that the file may be read."""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Sequence

MAX_STILLS = 12
CELL = (320, 240)
VIDEO_FRAMES = 6
# Self-contained movie files only, never playlists
MOVIE_FORMATS = "mov,matroska,avi"
MOVIES = (".mp4", ".m4v", ".mov", ".mkv", ".webm")


def _binaries():
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("Media previews require locally installed ffmpeg and ffprobe")
    return ffmpeg, ffprobe


def _still_format(path: Path) -> str:
    """The ffmpeg demuxer for a still, from its first bytes: never SVG, EPS, a playlist or an image sequence."""
    try:
        with path.open("rb") as source:
            header = source.read(16)
    except OSError as exc:
        raise ValueError(f"Cannot read image: {path.name}") from exc
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png_pipe"
    if header.startswith(b"\xff\xd8\xff"):
        return "jpeg_pipe"
    if header[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff_pipe"
    if header.startswith(b"BM"):
        return "bmp_pipe"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp_pipe"
    raise ValueError("Supported stills: PNG, JPEG, TIFF, BMP and WebP")


def _still(path: Path, bounds: tuple[int, int], *, clear: bool = False):
    """A still as a small JPEG, and its real size. ``clear``: one that may be see-through comes as a PNG and stays so."""
    ffmpeg, ffprobe = _binaries()
    kind = _still_format(path)
    guards = ["-protocol_whitelist", "file,pipe", "-format_whitelist", kind, "-f", kind]
    info = json.loads(_run([ffprobe, "-v", "error", *guards, "-show_entries",
                           "stream=width,height,pix_fmt", "-of", "json", str(path.resolve())]))
    try:
        see_through = clear and re.match(r"rgba|bgra|argb|abgr|ya|yuva|gbrap|pal8", info["streams"][0].get("pix_fmt") or "")
        size = (int(info["streams"][0]["width"]), int(info["streams"][0]["height"]))
        if min(size) <= 0 or size[0] * size[1] > 100_000_000:
            raise ValueError()
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise ValueError("Image dimensions are invalid or exceed 100 megapixels") from exc
    scale = f"scale=w='min({bounds[0]},iw)':h='min({bounds[1]},ih)':force_original_aspect_ratio=decrease"
    data = _run([ffmpeg, "-v", "error", "-nostdin", *guards, "-i", str(path.resolve()),
                 "-frames:v", "1", "-vf", scale, "-f", "image2pipe", *(("-c:v", "png") if see_through else ("-c:v", "mjpeg")),
                 "pipe:1"])
    return data, size


def image_preview(path: Path) -> tuple[bytes, str]:
    path = Path(path)
    picture, size = _still(path, (1024, 1024))
    return picture, f"{path.name}: {size[0]}x{size[1]}; preview bounded to 1024x1024"


def small(path: Path, side: int = 640) -> bytes:
    """A picture, or a movie's look near its start, no longer than ``side``: a JPEG, or a PNG when it may be see-through."""
    path = Path(path).resolve()
    if path.suffix.lower() not in MOVIES:
        return _still(path, (side, side), clear=True)[0]
    ffmpeg, _ = _binaries()
    guards = ["-protocol_whitelist", "file,pipe", "-format_whitelist", MOVIE_FORMATS]
    for second in ("1", "0"):  # a movie can be shorter than a second
        try:
            frame = _run([ffmpeg, "-v", "error", "-nostdin", *guards, "-ss", second, "-i", str(path), "-map", "0:v:0",
                          "-frames:v", "1", "-an", "-sn", "-vf", f"scale={side}:{side}:force_original_aspect_ratio=decrease",
                          "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "pipe:1"])
        except RuntimeError:
            continue
        if frame.startswith(b"\xff\xd8"):
            return frame
    raise RuntimeError("Local movie frame could not be decoded")


def _sheet(pictures, labels):
    """Pictures in a grid, three across, each with its label below. Labels are ASCII and made here, never file names."""
    ffmpeg, _ = _binaries()
    with tempfile.TemporaryDirectory(prefix="takama-preview-") as folder:
        command = [ffmpeg, "-v", "error", "-nostdin"]
        filters = []
        for index, (picture, label) in enumerate(zip(pictures, labels)):
            source = Path(folder) / f"{index}.jpg"
            source.write_bytes(picture)
            label_file = Path(folder) / f"{index}.txt"
            label_file.write_text(label, encoding="ascii")
            command += ["-protocol_whitelist", "file,pipe", "-f", "jpeg_pipe", "-i", str(source)]
            filters.append(f"[{index}:v]scale=320:240:force_original_aspect_ratio=decrease,"
                           f"pad=320:268:(ow-iw)/2:(240-ih)/2:color=0x202020,"
                           f"drawtext=textfile='{label_file}':expansion=none:fontsize=16:"
                           f"fontcolor=white:x=6:y=246[v{index}]")
        if len(pictures) > 1:
            columns = min(3, len(pictures))
            layout = "|".join(f"{(i % columns) * 320}_{(i // columns) * 268}" for i in range(len(pictures)))
            inputs = "".join(f"[v{i}]" for i in range(len(pictures)))
            filters.append(f"{inputs}xstack=inputs={len(pictures)}:layout={layout}:fill=0x202020[out]")
            target = "[out]"
        else:
            target = "[v0]"
        command += ["-filter_complex", ";".join(filters), "-map", target, "-frames:v", "1",
                    "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1"]
        return _run(command)


def contact_sheet(paths: Sequence[Path]) -> tuple[bytes, str]:
    if not 1 <= len(paths) <= MAX_STILLS:
        raise ValueError(f"Choose 1 to {MAX_STILLS} stills")
    pictures, labels, details = [], [], []
    for number, raw in enumerate(paths, 1):
        path = Path(raw)
        picture, size = _still(path, CELL)
        pictures.append(picture)
        labels.append(str(number))
        details.append(f"{number}. {path.name} ({size[0]}x{size[1]})")
    return _sheet(pictures, labels), "Numbered contact sheet:\n" + "\n".join(details)


def _run(command: list[str]) -> bytes:
    try:
        result = subprocess.run(command, capture_output=True, timeout=20, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Local media preview failed or timed out") from exc
    return result.stdout


def _time(seconds: float) -> str:
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(int(minutes), 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:06.3f}"


def video_strip(path: Path, *, start_seconds: float | None = None,
                end_seconds: float | None = None) -> tuple[bytes, str]:
    """Six frames of a movie, or of a stretch of it, taken at the middle of six equal parts."""
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError("Movie must be a local file")
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("Movie previews require locally installed ffmpeg and ffprobe")
    guards = ["-protocol_whitelist", "file,pipe", "-format_whitelist", MOVIE_FORMATS]
    raw = _run([ffprobe, "-v", "error", *guards, "-show_entries", "format=duration:stream=width,height,codec_type",
                "-of", "json", str(path)])
    try:
        info = json.loads(raw)
        duration = float(info["format"]["duration"])
        stream = next(s for s in info["streams"] if s.get("codec_type") == "video")
        width, height = int(stream["width"]), int(stream["height"])
        if not math.isfinite(duration) or duration <= 0 or min(width, height) <= 0:
            raise ValueError()
    except (ValueError, KeyError, TypeError, StopIteration) as exc:
        raise ValueError("Movie has no usable video duration or dimensions") from exc
    start = 0.0 if start_seconds is None else start_seconds
    end = duration if end_seconds is None else end_seconds
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (start, end)):
        raise ValueError("Movie interval must contain finite seconds")
    if not 0 <= start < end <= duration:
        raise ValueError("Movie interval must lie inside its duration")
    pictures, labels = [], []
    for index in range(VIDEO_FRAMES):
        timestamp = start + (end - start) * (index + 0.5) / VIDEO_FRAMES
        frame = _run([ffmpeg, "-v", "error", "-nostdin", *guards, "-ss", str(timestamp),
                      "-i", str(path), "-map", "0:v:0", "-frames:v", "1", "-an", "-sn",
                      "-vf", "scale=320:240:force_original_aspect_ratio=decrease",
                      "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1"])
        if not frame.startswith(b"\xff\xd8"):
            raise RuntimeError("Local movie frame could not be decoded")
        pictures.append(frame)
        labels.append(_time(timestamp))
    metadata = (f"{path.name}: {width}x{height}, duration {_time(duration)}; "
                f"6 sampled frames {_time(start)}–{_time(end)}; audio not reviewed")
    return _sheet(pictures, labels), metadata
