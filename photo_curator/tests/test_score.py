import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from PIL import Image

from photo_curator.models import Asset
from photo_curator.score import score_assets


def asset(uid, path):
    return Asset(
        pk=1, uuid=uid, filename=f"{uid}.jpg", date=datetime(2026, 12, 12, 19, 0),
        kind="photo", duration=0, width=4000, height=3000, lat=None, lon=None,
        favorite=False, edited=False, screenshot=False, hidden=False,
        aesthetic=0.5, curation=0.2, iconic=0.0, face_area=0.0,
        image_path=path, analyzed=True,
    )


class ScoreTests(unittest.TestCase):
    def test_face_bonus_raises_score(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            p1, p2 = td / "a.jpg", td / "b.jpg"
            Image.new("RGB", (640, 480), (120, 140, 160)).save(p1)
            Image.new("RGB", (640, 480), (120, 140, 160)).save(p2)
            a, b = asset("a", p1), asset("b", p2)
            vision = {
                str(p1.resolve()): {
                    "faces": 2, "face_quality": 1.0, "eyes_open": 1.0, "smile": 1.0
                }
            }
            score_assets([a, b], vision)
            self.assertGreater(a.score, b.score)
            self.assertEqual(a.breakdown["face_quality"], 1.0)
            self.assertNotIn("face_quality", b.breakdown)

    def test_without_vision(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.jpg"
            Image.new("RGB", (640, 480), (10, 120, 60)).save(p)
            a = asset("a", p)
            score_assets([a])
            self.assertGreater(a.score, 0)
            self.assertTrue(a.breakdown)


if __name__ == "__main__":
    unittest.main()
