"""Measure sRGB contrast on text-free painted crops (Python stdlib only).

This conservative rectangle minimum supplements axe/manual inspection; it does
not certify a whole page or replace screen-reader/interaction assessment.
"""
import json
import math
import re
import struct
import zlib
from pathlib import Path

root = Path(__file__).parent


def pixels(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    position, compressed = 8, b""
    while position < len(data):
        length = struct.unpack_from(">I", data, position)[0]
        kind = data[position + 4:position + 8]
        body = data[position + 8:position + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", body)
            assert depth == 8 and color in (2, 6) and interlace == 0
        elif kind == b"IDAT":
            compressed += body
        position += length + 12
    channels = 3 if color == 2 else 4
    raw = zlib.decompress(compressed)
    previous = bytearray(width * channels)
    rows = []
    for y in range(height):
        offset = y * (width * channels + 1)
        mode = raw[offset]
        row = bytearray(raw[offset + 1:offset + width * channels + 1])
        for i in range(len(row)):
            left = row[i - channels] if i >= channels else 0
            up = previous[i]
            corner = previous[i - channels] if i >= channels else 0
            if mode == 0:
                predictor = 0
            elif mode == 1:
                predictor = left
            elif mode == 2:
                predictor = up
            elif mode == 3:
                predictor = (left + up) // 2
            else:
                assert mode == 4
                p = left + up - corner
                predictor = min((left, up, corner), key=lambda v: abs(p - v))
            row[i] = (row[i] + predictor) & 255
        rows.append([tuple(row[x:x + 3]) for x in range(0, len(row), channels)])
        previous = row
    return width, height, rows


def luminance(rgb):
    linear = [v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + .055) / 1.055) ** 2.4 for v in rgb]
    return sum(v * w for v, w in zip(linear, [.2126, .7152, .0722]))


results = []
for item in json.loads((root / "paint.json").read_text(encoding="utf-8")):
    paint = item["paint"]
    if paint["ariaHidden"]:
        results.append({"name": item["name"], "result": "decorative aria-hidden; text contrast not applicable"})
        continue
    color = [float(v) for v in re.findall(r"[\d.]+", paint["color"])]
    alpha = paint["alpha"] * (color[3] if len(color) == 4 else 1)
    expected = next((float(c["data"]["expectedContrastRatio"].split(":")[0]) for c in item["checks"] if c["data"] and "expectedContrastRatio" in c["data"]), 4.5)
    width, height, rows = pixels(root / (item["name"] + "-background.png"))
    ratios = []
    for box in paint["boxes"]:
        for y in range(max(0, math.ceil(box["y"])), min(height, math.floor(box["y"] + box["height"]))):
            for x in range(max(0, math.ceil(box["x"])), min(width, math.floor(box["x"] + box["width"]))):
                bg = rows[y][x]
                fg = [alpha * v + (1 - alpha) * b for v, b in zip(color[:3], bg)]
                a, b = sorted([luminance(fg), luminance(bg)])
                ratios.append((b + .05) / (a + .05))
    results.append({"name": item["name"], "selector": item["selector"], "minimum_ratio": round(min(ratios), 3) if ratios else None, "expected": expected, "pixels": len(ratios), "result": "pass" if ratios and min(ratios) >= expected else "needs review"})
(root / "measurements.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
print(json.dumps(results, indent=2))
