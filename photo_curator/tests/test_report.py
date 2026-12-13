import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from PIL import Image

from photo_curator.models import Asset, Cluster, Event
from photo_curator.report import write_report


def make_asset(uid, dt, path, decision="keep", score=0.7):
    return Asset(
        pk=1, uuid=uid, filename=f"{uid}.jpg", date=dt, kind="photo", duration=0,
        width=640, height=480, lat=None, lon=None, favorite=False, edited=False,
        screenshot=False, hidden=False, aesthetic=0.5, curation=0.2, iconic=0.0,
        face_area=0.0, image_path=path, analyzed=True, score=score,
        decision=decision, reason="test", breakdown={"apple": 0.5},
    )


class ReportTests(unittest.TestCase):
    def test_writes_plan_and_thumbnails(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            img = td / "src.jpg"
            Image.new("RGB", (640, 480), (90, 120, 200)).save(img)
            t = datetime(2026, 12, 12, 19, 0)
            keep = make_asset("keep-uuid", t, img, "keep", 0.8)
            trash = make_asset("trash-uuid", t, img, "trash", 0.3)
            event = Event("evt-test", t, t, [keep, trash])
            clusters = [Cluster("c01-photo", "photo", [keep, trash])]
            out = td / "report"
            plan = write_report(event, clusters, out, library=td, keep_photos=1, keep_videos=0)

            self.assertEqual(plan["counts"]["keep"], 1)
            self.assertEqual(plan["counts"]["trash"], 1)
            self.assertTrue((out / "index.html").exists())
            self.assertEqual(len(list((out / "thumbs").iterdir())), 2)
            saved = json.loads((out / "plan.json").read_text())
            self.assertEqual(len(saved["decisions"]), 2)
            html = (out / "index.html").read_text()
            self.assertIn("keep-uuid", html)
            self.assertIn('id="plan-data"', html)


if __name__ == "__main__":
    unittest.main()
