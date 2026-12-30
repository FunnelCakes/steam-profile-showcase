"""Offline CLI checks using only generated color swatches and temporary files."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw, ImageSequence


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class ShowcaseSmokeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="showcase-test-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        Image.new("RGB", (1280, 720), "#102140").save(self.root / "background.png")
        # Every column has a distinct color so one-pixel seam errors are detectable.
        art = Image.new("RGBA", (615, 96))
        draw = ImageDraw.Draw(art)
        for x in range(art.width):
            draw.line((x, 0, x, art.height - 1), fill=(x % 256, x // 3, 70, 180))
        art.save(self.root / "subject.png")

    def cli(self, script, *args, error=None):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / script), *args],
            cwd=self.root, capture_output=True, text=True, timeout=120,
        )
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)

    def render(self, name, **options):
        recipe = dict(image="subject.png", background="background.png",
                      height=96, origin=[230, 120], layers=[{"feather": 0}])
        recipe.update(options)
        path = self.root / (name + ".json")
        path.write_text(json.dumps(recipe), encoding="utf-8")
        self.cli("render.py", path.name, "--out", name)
        return self.root / name

    def test_split_skips_exactly_nine_pixels(self):
        full = self.render("full", layout="featured", width=615)
        split = self.render("split", layout="split")
        with Image.open(full / "main.png") as whole:
            self.assertEqual(whole.size, (615, 96))
            for name, start, end in [("main", 0, 506), ("right", 515, 615)]:
                with self.subTest(name=name), Image.open(split / (name + ".png")) as part:
                    self.assertEqual(part.size, (end - start, 96))
                    self.assertEqual(part.tobytes(), whole.crop((start, 0, end, 96)).tobytes())

    def test_gifs_preserve_split_timing(self):
        folder = self.render(
            "motion", layout="split", mode="animated", seconds=0.5, fps=12,
            lights=[{"at": [x, 0.5], "radius": 24} for x in (0.4, 0.92)],
        )
        # GIF delays are in centiseconds. Check cumulative timing at a fractional rate.
        times = []
        for name in ("main.gif", "right.gif"):
            with Image.open(folder / name) as image:
                self.assertEqual(image.info["loop"], 0)
                delays = [frame.info["duration"] for frame in ImageSequence.Iterator(image)]
                self.assertEqual(len(delays), 6)
                self.assertEqual(sum(delays), 500)
                for n in range(1, 7):
                    self.assertAlmostEqual(sum(delays[:n]), n * 1000 / 12, delta=5)
                times.append(delays)
        self.assertEqual(times[0], times[1])

    def test_review_rejects_changed_files(self):
        folder = self.render("review")
        manifest = (folder / "review.json").read_bytes()
        self.assertEqual(json.loads(manifest)["state"], "preview_only")
        code = hashlib.sha256(manifest).hexdigest()[:12]
        args = ("verify.py", "review.json", "review", "--expected")
        self.cli(*args, code)
        self.cli(*args, "wrong-id", error="version")
        for path, message in [
            (folder / "preview.html", "Preview changed"),
            (folder / "main.png", "Artwork changed"),
            (self.root / "subject.png", "inputs changed"),
        ]:
            with self.subTest(file=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"changed")
                try:
                    self.cli(*args, code, error=message)
                finally:
                    path.write_bytes(original)

    def test_rank_uses_visual_match_and_counts_uncached_items(self):
        Image.new("RGB", (1280, 720), "#ffbb30").save(self.root / "warm.png")
        catalog = {"items": [
            {"id": "1", "path": "warm.png", "cost": 0, "status": "owned"},
            {"id": "2", "path": "background.png", "cost": 500, "status": "unknown"},
            {"id": "3", "path": "missing.png"},
        ]}
        (self.root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        self.cli("rank.py", "background.png", "catalog.json", "--out", "rank")
        result = json.loads((self.root / "rank" / "ranked.json").read_text(encoding="utf-8"))
        self.assertEqual(result["top_ids"], "2,1")
        self.assertEqual(result["counts"]["uncached"], 1)
        with Image.open(self.root / "rank" / "contact.jpg") as sheet:
            sheet.verify()


if __name__ == "__main__":
    unittest.main()
