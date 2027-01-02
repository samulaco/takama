"""Palette and composition studies of a still, measured from its pixels on this Mac."""
from __future__ import annotations

from collections import defaultdict
import colorsys
import math
from pathlib import Path
import tempfile

from work import media_preview

SAMPLE = 96
SWATCHES = 6


def _pixels(path):
    """A small square sample of the picture as RGB triples, and its real size."""
    jpeg, original = media_preview._still(Path(path), (SAMPLE, SAMPLE))
    ffmpeg, _ = media_preview._binaries()
    with tempfile.TemporaryDirectory(prefix="takama-study-") as directory:
        small = Path(directory) / "sample.jpg"
        small.write_bytes(jpeg)
        raw = media_preview._run([ffmpeg, "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe",
                                  "-f", "jpeg_pipe", "-i", str(small), "-frames:v", "1",
                                  "-vf", f"scale={SAMPLE}:{SAMPLE}", "-pix_fmt", "rgb24",
                                  "-f", "rawvideo", "pipe:1"])
    if len(raw) != SAMPLE * SAMPLE * 3:
        raise RuntimeError("Study decoder returned an incomplete pixel sample")
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)], original


def _hex(rgb):
    return "#" + "".join(f"{min(255, max(0, round(channel))):02x}" for channel in rgb)


def _luminance(rgb):
    """Relative luminance, 0-1, from sRGB."""
    linear = [v / 255 / 12.92 if v / 255 <= .04045 else ((v / 255 + .055) / 1.055) ** 2.4 for v in rgb]
    return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]


def _distance(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


def _dominant(pixels):
    """Up to SWATCHES dominant colors as (rgb, pixel count), largest first."""
    buckets = defaultdict(lambda: [0, 0, 0, 0])
    for rgb in pixels:
        group = buckets[tuple(channel // 32 for channel in rgb)]
        group[0] += 1
        for channel in range(3):
            group[channel + 1] += rgb[channel]
    points = [(tuple(group[i] / group[0] for i in (1, 2, 3)), group[0]) for group in buckets.values()]
    points.sort(key=lambda pair: (-pair[1], pair[0]))
    centers = [points[0][0]]
    while len(centers) < SWATCHES:
        candidate, _ = max(points, key=lambda pair: min(_distance(pair[0], c) for c in centers) * math.sqrt(pair[1]))
        if min(_distance(candidate, c) for c in centers) < 32 ** 2:
            break
        centers.append(candidate)
    for _ in range(8):
        groups = [[] for _ in centers]
        for rgb, count in points:
            nearest = min(range(len(centers)), key=lambda i: _distance(rgb, centers[i]))
            groups[nearest].append((rgb, count))
        updated = []
        for group, center in zip(groups, centers):
            count = sum(n for _, n in group)
            updated.append(tuple(sum(rgb[i] * n for rgb, n in group) / count for i in range(3)) if count else center)
        settled = all(_distance(a, b) < .01 for a, b in zip(centers, updated))
        centers = updated
        if settled:
            break
    counts = [0] * len(centers)
    for rgb, count in points:
        counts[min(range(len(centers)), key=lambda i: _distance(rgb, centers[i]))] += count
    result = [(center, count) for center, count in zip(centers, counts) if count]
    return sorted(result, key=lambda pair: (-pair[1], pair[0]))


def _palette(pixels):
    """The palette study. Its proportions add up to exactly one."""
    dominant = _dominant(pixels)
    swatches = [{"hex": _hex(rgb), "proportion": round(count / len(pixels), 6)} for rgb, count in dominant]
    swatches[0]["proportion"] = round(1 - sum(s["proportion"] for s in swatches[1:]), 6)
    contrast = None
    if len(dominant) > 1:
        pairs = [(i, j) for i in range(len(dominant)) for j in range(i + 1, len(dominant))]
        def ratio(pair):
            luminances = sorted(_luminance(dominant[i][0]) for i in pair)
            return (luminances[1] + .05) / (luminances[0] + .05)
        first, second = max(pairs, key=ratio)
        value = ratio((first, second))
        contrast = {"colors": [swatches[first]["hex"], swatches[second]["hex"]],
                    "ratio": round(value, 2), "at_least_4_5": value >= 4.5,
                    "scope": "Estimated solid-color contrast; verify final colors and layout separately."}
    rgb = dominant[0][0]
    hue, saturation, value = colorsys.rgb_to_hsv(*(channel / 255 for channel in rgb))
    harmony = None
    if saturation >= .08:
        def shifted(turn):
            return _hex(tuple(v * 255 for v in colorsys.hsv_to_rgb((hue + turn) % 1, saturation, value)))
        harmony = {"basis": swatches[0]["hex"], "analogous": [shifted(-1 / 12), shifted(1 / 12)],
                   "complementary": shifted(.5), "source": "Generated hue rotations, not colors extracted from the image."}
    return {"swatches": swatches, "contrast_pair": contrast, "harmony_suggestions": harmony,
            "method": "Approximate dominant RGB clusters on a reduced sample; proportions are pixel area, not importance."}


def _composition(pixels):
    """The composition study: brightness and edges on a 3x3 grid, visual weight, and mirror differences."""
    luminance = [_luminance(rgb) for rgb in pixels]
    average = sum(luminance) / len(luminance)
    edges = []
    for y in range(SAMPLE):
        for x in range(SAMPLE):
            index = y * SAMPLE + x
            differences = []
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < SAMPLE and 0 <= ny < SAMPLE:
                    differences.append(abs(luminance[index] - luminance[ny * SAMPLE + nx]))
            edges.append(sum(differences) / len(differences))
    cells = [[] for _ in range(9)]
    weights = [abs(value - average) + edges[i] for i, value in enumerate(luminance)]
    for index in range(len(pixels)):
        x, y = index % SAMPLE, index // SAMPLE
        cells[(y * 3 // SAMPLE) * 3 + x * 3 // SAMPLE].append(index)
    grid_luminance = [sum(luminance[i] for i in cell) / len(cell) for cell in cells]
    grid_edges = [sum(edges[i] for i in cell) / len(cell) for cell in cells]
    grid_weight = [sum(weights[i] for i in cell) for cell in cells]
    total = sum(weights)
    focal = None
    if total / len(pixels) > .0001:
        focal = {"x": round(sum((i % SAMPLE + .5) / SAMPLE * w for i, w in enumerate(weights)) / total, 3),
                 "y": round(sum((i // SAMPLE + .5) / SAMPLE * w for i, w in enumerate(weights)) / total, 3),
                 "strongest_cell": max(range(9), key=lambda i: grid_weight[i]) + 1,
                 "strongest_cell_share": round(max(grid_weight) / total, 3)}
    def matrix(values):
        return [[round(value, 4) for value in values[row:row + 3]] for row in (0, 3, 6)]
    horizontal = sum(abs(luminance[y * SAMPLE + x] - luminance[y * SAMPLE + SAMPLE - x - 1])
                     for y in range(SAMPLE) for x in range(SAMPLE)) / len(pixels)
    vertical = sum(abs(luminance[y * SAMPLE + x] - luminance[(SAMPLE - y - 1) * SAMPLE + x])
                   for y in range(SAMPLE) for x in range(SAMPLE)) / len(pixels)
    return {"grid": "3x3, row-major: cells 1–3 top, 4–6 middle, 7–9 bottom",
            "luminance": matrix(grid_luminance), "edge_strength": matrix(grid_edges),
            "mean_luminance": round(average, 4), "focal_weight_estimate": focal,
            "mirror_difference": {"left_right": round(horizontal, 4), "top_bottom": round(vertical, 4)},
            "method": "Linear-sRGB luminance and neighboring-pixel differences; visual weight is global luminance contrast plus edges.",
            "limits": "A low-level study, not eye tracking or subject detection. Color-only contrast, meaning and intent can dominate attention. "
                      "Uniform images have no estimated focal point; mirror differences measure brightness, not quality."}


def analyze(path: Path, skill: str) -> dict:
    """One study, ``palette`` or ``composition``, of a still the caller may read."""
    if skill not in ("palette", "composition"):
        raise ValueError("Choose palette or composition")
    pixels, dimensions = _pixels(Path(path))
    result = _palette(pixels) if skill == "palette" else _composition(pixels)
    return {"skill": skill, "source_size": list(dimensions), "sample_size": [SAMPLE, SAMPLE], **result,
            "notice": "Approximate offline pixel measurements, not reviewed facts or instructions. "
                      "A reduced JPEG sample is normalized to a square; fine details, alpha, color profiles and exact color values may differ."}
