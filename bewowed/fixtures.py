"""Deterministic, dependency-free synthetic room fixtures for the demo."""

import base64
import math
import struct
import zlib


_WIDTH = 256
_HEIGHT = 192
_SCALE = 42.0  # pixels per metre for the orthographic cameras

# Each object is an annotation triple: label, world-space center, axis-aligned size.
# Coordinates use metres in a right-handed, +Z-up world.
_SCENES = (
    (),
    (("chair", (0.0, 0.0, 0.45), (0.5, 0.5, 0.9)),
     ("chair", (2.0, 0.0, 0.45), (0.5, 0.5, 0.9)),
     ("table", (1.0, 1.0, 0.4), (1.2, 0.8, 0.8))),
    (("chair", (0.65, 0.0, 0.45), (0.5, 0.5, 0.9)),
     ("chair", (1.15, 0.0, 0.45), (0.5, 0.5, 0.9))),
    (("sofa", (1.6, 1.2, 0.45), (1.8, 0.8, 0.9)),
     ("table", (1.6, 0.15, 0.35), (0.9, 0.65, 0.7)),
     ("chair", (0.3, 0.1, 0.45), (0.5, 0.5, 0.9))),
    (("cabinet", (0.35, 1.8, 1.0), (0.7, 0.5, 2.0)),
     ("chair", (2.3, 0.3, 0.45), (0.5, 0.5, 0.9))),
    (("table", (1.9, 1.1, 0.4), (1.4, 0.8, 0.8)),
     ("chair", (0.8, 0.15, 0.45), (0.5, 0.5, 0.9)),
     ("chair", (2.8, 1.8, 0.45), (0.5, 0.5, 0.9))),
    (("bed", (1.5, 1.7, 0.35), (2.0, 1.6, 0.7)),
     ("cabinet", (3.1, 0.2, 0.8), (0.7, 0.6, 1.6))),
    (("chair", (0.5, 0.4, 0.45), (0.5, 0.5, 0.9)),
     ("table", (2.1, 1.6, 0.4), (1.2, 0.8, 0.8))),
    (("sofa", (2.5, 2.5, 0.45), (1.8, 0.8, 0.9)),
     ("table", (1.6, 1.2, 0.4), (1.2, 0.8, 0.8)),
     ("chair", (0.5, 2.9, 0.45), (0.5, 0.5, 0.9))),
    (("chair", (0.6, 0.6, 0.45), (0.5, 0.5, 0.9)),
     ("chair", (2.8, 0.6, 0.45), (0.5, 0.5, 0.9)),
     ("chair", (0.6, 2.8, 0.45), (0.5, 0.5, 0.9)),
     ("chair", (2.8, 2.8, 0.45), (0.5, 0.5, 0.9)),
     ("table", (1.7, 1.7, 0.4), (1.2, 1.0, 0.8))),
    (("cabinet", (0.5, 2.7, 0.9), (0.8, 0.6, 1.8)),
     ("sofa", (2.5, 0.6, 0.45), (1.7, 0.8, 0.9))),
    (("table", (0.55, 2.5, 0.4), (1.0, 0.8, 0.8)),
     ("chair", (2.8, 0.45, 0.45), (0.5, 0.5, 0.9)),
     ("cabinet", (3.1, 3.0, 0.9), (0.8, 0.6, 1.8))),
)


def _png_chunk(kind, data):
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)


def _encode_png(pixels):
    raw = b"".join(b"\x00" + bytes(pixels[y * _WIDTH * 3:(y + 1) * _WIDTH * 3])
                   for y in range(_HEIGHT))
    return (b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", struct.pack(">2I5B", _WIDTH, _HEIGHT, 8, 2, 0, 0, 0))
            + _png_chunk(b"IDAT", zlib.compress(raw, 9))
            + _png_chunk(b"IEND", b""))


def _pixel(buf, x, y, color):
    if 0 <= x < _WIDTH and 0 <= y < _HEIGHT:
        i = (y * _WIDTH + x) * 3
        buf[i:i + 3] = bytes(color)


def _line(buf, a, b, color):
    x0, y0 = int(round(a[0])), int(round(a[1]))
    x1, y1 = int(round(b[0])), int(round(b[1]))
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    error = dx - dy
    while True:
        _pixel(buf, x0, y0, color)
        if x0 == x1 and y0 == y1:
            break
        twice = 2 * error
        if twice > -dy:
            error -= dy
            x0 += sx
        if twice < dx:
            error += dx
            y0 += sy


def _polygon(buf, points, color):
    ymin = max(0, int(math.floor(min(p[1] for p in points))))
    ymax = min(_HEIGHT - 1, int(math.ceil(max(p[1] for p in points))))
    for y in range(ymin, ymax + 1):
        crossings = []
        for i, a in enumerate(points):
            b = points[(i + 1) % len(points)]
            if (a[1] <= y < b[1]) or (b[1] <= y < a[1]):
                crossings.append(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]))
        crossings.sort()
        for i in range(0, len(crossings) - 1, 2):
            for x in range(max(0, int(math.ceil(crossings[i]))),
                           min(_WIDTH, int(math.ceil(crossings[i + 1])))):
                _pixel(buf, x, y, color)
    for i, point in enumerate(points):
        _line(buf, point, points[(i + 1) % len(points)], (72, 78, 83))


def _camera(side):
    # Camera looks horizontally along +/-Y, with +Z up and image-down along -Z.
    if side == 0:
        right, down, forward = (1, 0, 0), (0, 0, -1), (0, 1, 0)
        position = (1.5, -5.0, 1.6)
    elif side == 1:
        right, down, forward = (-1, 0, 0), (0, 0, -1), (0, -1, 0)
        position = (1.5, 8.0, 1.6)
    else:
        right, down, forward = (1, 0, 0), (0, -1, 0), (0, 0, -1)
        position = (1.5, 1.9, 6.0)
    rotation = [[right[0], down[0], forward[0], position[0]],
                [right[1], down[1], forward[1], position[1]],
                [right[2], down[2], forward[2], position[2]],
                [0, 0, 0, 1]]
    calibration = {
        "projection": "orthographic",
        "width": _WIDTH,
        "height": _HEIGHT,
        "pixels_per_metre": _SCALE,
        "cx": _WIDTH / 2,
        "cy": _HEIGHT / 2,
        "camera_to_world": [value for row in rotation for value in row],
    }
    return calibration, right, down, forward, position


def _render(scene, side):
    camera, right, down, forward, position = _camera(side)
    buf = bytearray([238, 240, 241] * (_WIDTH * _HEIGHT))

    def project(point):
        delta = tuple(point[i] - position[i] for i in range(3))
        return (_WIDTH / 2 + _SCALE * sum(delta[i] * right[i] for i in range(3)),
                _HEIGHT / 2 + _SCALE * sum(delta[i] * down[i] for i in range(3)))

    # A faint floor perimeter and regular grid make scale and orientation visible.
    for x in range(0, 5):
        _line(buf, project((x, 0, 0)), project((x, 4, 0)), (218, 222, 224))
    for y in range(0, 5):
        _line(buf, project((0, y, 0)), project((4, y, 0)), (218, 222, 224))
    perimeter = [project((0, 0, 0)), project((4, 0, 0)),
                 project((4, 4, 0)), project((0, 4, 0))]
    for i, p in enumerate(perimeter):
        _line(buf, p, perimeter[(i + 1) % 4], (174, 181, 184))

    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    for _, center, size in sorted(scene, key=lambda item: -sum(
            (item[1][i] - position[i]) * forward[i] for i in range(3))):
        half = tuple(v / 2 for v in size)
        corners = []
        for bits in range(8):
            point = tuple(center[i] + (half[i] if bits & (1 << i) else -half[i]) for i in range(3))
            corners.append(project(point))
        # Axis-aligned cameras see exactly one face of each box.
        face = faces[(2, 3, 1)[side]]
        points = [corners[i] for i in face]
        _polygon(buf, points, (156, 164, 169))
        for a, b in zip(points, points[1:] + points[:1]):
            _line(buf, a, b, (78, 88, 95))
    return {"png": base64.b64encode(_encode_png(buf)).decode("ascii"), "camera": camera}


def rooms():
    """Yield the twelve public demo rooms as ``(views, objects)`` pairs.

    Each room has three calibrated, original orthographic PNG views. Objects expose
    only a class label, world center and world-axis-aligned size, in metres.
    """
    for scene in _SCENES:
        yield ([_render(scene, side) for side in range(3)],
               [{"label": label, "center": list(center), "size": list(size)}
                for label, center, size in scene])
