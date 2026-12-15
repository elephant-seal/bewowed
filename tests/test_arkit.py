import io
import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from bewowed import arkit
import sweep


class ARKitTests(unittest.TestCase):
    def test_unique_visits(self):
        rows = [
            dict(
                fold="Validation",
                sky_direction="Up",
                is_in_threedod="True",
                visit_id=str(i // 2),
                video_id=str(i),
            )
            for i in range(20)
        ]
        rows.append(dict(rows[0], fold="Training", visit_id="99"))

        def draw(seed):
            return list(arkit.candidates(rows, random.Random(seed)))

        self.assertEqual(draw(1), draw(1))
        self.assertNotEqual(draw(1), draw(2))
        self.assertEqual({v for v, _ in draw(1)}, set(map(str, range(10))))

    def test_world_extents(self):
        box = dict(
            centroid=[1, 2, 3],
            axesLengths=[4, 5, 6],
            normalizedAxes=[0, -1, 0, 0, 0, 1, 1, 0, 0],
        )
        items = [dict(label="chair", segments=dict(obbAligned=box)), dict(label="sink")]
        self.assertEqual(
            arkit.objects(dict(data=items)),
            [dict(label="chair", center=[1, 2, 3], size=[6, 4, 5])],
        )

    def test_partial_zip(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("unused", b"x" * 1000000)
            archive.writestr("selected", b"frame")
        raw = data.getvalue()
        with (
            patch.object(arkit, "urlopen") as url,
            patch.object(arkit, "fetch") as fetch,
        ):
            url.return_value.__enter__.return_value.headers = {
                "Content-Length": len(raw)
            }
            fetch.side_effect = lambda url, span: raw[slice(*span)]
            with zipfile.ZipFile(arkit.RemoteZip("https://example.org")) as archive:
                self.assertEqual(archive.read("selected"), b"frame")
            self.assertLess(
                sum(b - a for _, (a, b) in (c.args for c in fetch.call_args_list)),
                len(raw),
            )

    def test_range_ignored(self):
        with patch.object(arkit, "urlopen") as url:
            response = url.return_value.__enter__.return_value
            response.status = 200
            with self.assertRaises(IOError):
                arkit.fetch("https://example.org", (10, 20))
            response.read.assert_not_called()

    def test_timeout_removes_attachments(self):
        paths = []

        def timeout(args, **kwargs):
            paths.append(Path(kwargs["cwd"]) / "0.png")
            self.assertTrue(paths[0].exists())
            raise subprocess.TimeoutExpired(args, 60)

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(sweep, "root", Path(d)),
            patch.object(subprocess, "run", timeout),
        ):
            sweep.run((("model", "low"), 0, json.dumps(dict(views=[dict(png="YWJj")]))))
            self.assertFalse(paths[0].parent.exists())
            self.assertEqual((Path(d) / "model-low/0").read_text(), "timeout")

    def test_one_sample_reused_across_models_and_levels(self):
        lines = ["first", "second", "third"]
        seen = {}

        def collect(job, client=None):
            config, index, line = job
            seen.setdefault(config, {})[index] = line

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(sweep, "root", Path(directory)), \
                patch.object(sweep, "prompt"), \
                patch.object(sweep.sys, "argv", ["sweep.py", "--provider", "codex", "--arkit", "--seed", "7"]), \
                patch.object(arkit, "sample", return_value=lines) as sample, \
                patch.object(sweep, "run", collect), \
                patch.object(sweep, "summarize", return_value=["", "", 0, 3, 0]), \
                patch.object(subprocess, "run"), patch("builtins.print"):
            sweep.main()
            sample.assert_called_once_with(sweep.root, 7, 3)
        self.assertEqual(len(seen), 12)
        for inputs in seen.values():
            self.assertEqual(inputs, dict(enumerate(lines)))
