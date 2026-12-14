"""Sample ARKitScenes validation visits without storing archives or images."""

import base64
import csv
import io
import json
import random
import struct
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

from . import CLASSES

BASE = (
    "https://docs-assets.developer.apple.com/ml-research/datasets/arkitscenes/v1/raw/"
)
LIMIT = 8 * 1024 * 1024
PROMPT = """Use only the attached images in views order. No tools or file access.
Estimate all distinct objects of the listed classes in the scanned room across
these partial views. Each camera has intrinsics [width,height,fx,fy,cx,cy]
in pixels and world_to_camera [rx,ry,rz,tx,ty,tz]. The first three values
are an axis-angle rotation vector in radians. Camera point = R * world point
+ translation, with camera x right, y down, z forward. World Z is up.
Return enclosing world-axis-aligned boxes in metres.
"""


def fetch(url, span=None):
    headers = {}
    if span:
        start, stop = span
        headers["Range"] = f"bytes={start}-{stop - 1}"
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        if span and (
            response.status != 206
            or not response.headers.get("Content-Range", "").startswith(
                f"bytes {start}-{stop - 1}/"
            )
        ):
            raise IOError("Server did not honor range request")
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT or (span and len(data) != stop - start):
            raise IOError("Unexpected asset size")
        return data


class RemoteZip(io.RawIOBase):
    """Seekable, bounded read window for Python's ZIP reader."""

    def __init__(self, url):
        self.url = url
        with urlopen(Request(url, method="HEAD"), timeout=30) as response:
            self.length = int(response.headers["Content-Length"])
        self.position = self.offset = 0
        self.window = b""

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        pos = (0, self.position, self.length)[whence] + offset
        if pos < 0:
            raise OSError("Invalid ZIP position")
        self.position = pos
        return pos

    def read(self, size=-1):
        start = self.position
        end = self.length if size < 0 else min(self.length, start + size)
        if end <= start:
            return b""
        if end - start > LIMIT:
            raise IOError("ZIP read too large")
        if start < self.offset or end > self.offset + len(self.window):
            self.offset = max(0, start - 65536) if end == self.length else start
            stop = min(self.length, max(end, start + 262144))
            self.window = fetch(self.url, (self.offset, stop))
        self.position = end
        return self.window[start - self.offset : end - self.offset]


def objects(annotation):
    result = []
    for item in annotation["data"]:
        label = item["label"].lower().strip()
        if label not in CLASSES:
            continue
        box = item["segments"]["obbAligned"]
        axes = box["normalizedAxes"]
        size = [
            sum(
                abs(axes[3 * i + j]) * length
                for i, length in enumerate(box["axesLengths"])
            )
            for j in range(3)
        ]
        result.append(dict(label=label, center=box["centroid"], size=size))
    return result


def candidates(rows, rng):
    visits = {}
    for row in rows:
        if (
            row["fold"] == "Validation"
            and row["sky_direction"] == "Up"
            and row["is_in_threedod"] == "True"
            and row["visit_id"].isdigit()
            and row["video_id"].isdigit()
        ):
            visits.setdefault(row["visit_id"], []).append(row["video_id"])
    keys = sorted(visits)
    rng.shuffle(keys)
    for visit in keys:
        yield visit, rng.choice(sorted(visits[visit]))


def members(archive, suffix):
    return {
        float(Path(name).stem.split("_")[-1]): name
        for name in archive.namelist()
        if name.endswith(suffix) and not Path(name).name.startswith(".")
    }


def read_member(archive, name):
    if archive.getinfo(name).file_size > LIMIT:
        raise IOError("Oversized frame")
    return archive.read(name)


def frames(url):
    poses = {}
    for line in fetch(url + "lowres_wide.traj").decode().splitlines():
        stamp, *pose = map(float, line.split())
        poses[stamp] = pose
    with (
        zipfile.ZipFile(RemoteZip(url + "lowres_wide.zip")) as images,
        zipfile.ZipFile(RemoteZip(url + "lowres_wide_intrinsics.zip")) as calibration,
    ):
        names = members(images, ".png")
        params = members(calibration, ".pincam")
        # Some RGB frames have no tracking. Sample only synchronized triplets.
        lookup = {round(t, 3): t for t in poses}
        times = sorted(names.keys() & params.keys() & lookup.keys())
        if len(times) < 3:
            raise ValueError("Insufficient calibrated images")
        for index in range(3):
            t = times[(2 * index + 1) * len(times) // 6]
            nearest = lookup[t]
            png = read_member(images, names[t])
            intr = list(map(float, read_member(calibration, params[t]).split()))
            if list(struct.unpack(">II", png[16:24])) != intr[:2]:
                raise ValueError("Image size mismatch")
            yield dict(
                png=base64.b64encode(png).decode(),
                camera=dict(
                    intrinsics=intr, world_to_camera=poses[nearest], timestamp=t
                ),
            )


def sample(root, seed, count):
    rows = csv.DictReader(fetch(BASE + "metadata.csv").decode().splitlines())
    manifest = dict(seed=seed, source=BASE, scenes=[])
    cases = []
    gold = []
    for visit, video in candidates(rows, random.Random(seed)):
        url = BASE + f"Validation/{video}/"
        boxes = objects(json.loads(fetch(url + video + "_3dod_annotation.json")))
        if not 1 <= len(boxes) <= 100:
            continue
        views = list(frames(url))
        manifest["scenes"].append(
            dict(
                visit=visit,
                video=video,
                timestamps=[v["camera"]["timestamp"] for v in views],
            )
        )
        cases.append(
            json.dumps(
                dict(
                    v=1,
                    id=video,
                    task="inventory",
                    units="m",
                    classes=CLASSES,
                    views=views,
                )
            )
        )
        gold.append(json.dumps(dict(v=1, id=video, objects=boxes)))
        print("Sampled", video, len(boxes), "objects", flush=True)
        if len(cases) == count:
            break
    if len(cases) != count:
        raise ValueError("Not enough eligible validation visits")
    (root / "cases").mkdir()
    (root / "cases/gold.jsonl").write_text("\n".join(gold) + "\n")
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return cases
