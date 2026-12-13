import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from photo_curator.cluster import add_signatures, cluster_assets
from photo_curator.models import Asset


def make_asset(uid, dt, path, score=0.5, kind="photo"):
    a = Asset(
        pk=1, uuid=uid, filename=f"{uid}.jpg", date=dt, kind=kind, duration=0,
        width=width, height=height, lat=None, lon=None, favorite=False, edited=False,
        screenshot=False, hidden=False, aesthetic=0.5, curation=0.2, iconic=0.0,
        face_area=0.0, image_path=path, analyzed=True, score=score,
    )
    return a


def draw_scene(path: Path, shift: int = 0, color=(40, 90, 160)):
    im = Image.new("RGB", (640, 480), (235, 235, 235))
    d = ImageDraw.Draw(im)
    d.rectangle([80 + shift, 90, 300 + shift, 300], fill=color)
    d.ellipse([340 + shift, 120, 520 + shift, 300], fill=(220, 120, 60))
    for i in range(6):
        d.line([(40, 360 + i * 10), (600, 360 + i * 10)], fill=(60, 60, 60), width=2)
    im.save(path)


width, height = 640, 480


class ClusterTests(unittest.TestCase):
    def test_near_duplicates_cluster(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            t = datetime(2026, 12, 12, 19, 0)
            paths = []
            for i, shift in enumerate([0, 4, 6]):
                p = td / f"a{i}.jpg"
                draw_scene(p, shift=shift)
                paths.append(p)
            p = td / "distinct.jpg"
            im = Image.new("RGB", (640, 480), (20, 160, 40))
            ImageDraw.Draw(im).ellipse([100, 100, 400, 400], fill=(250, 250, 10))
            im.save(p)
            paths.append(p)

            assets = [make_asset(f"a{i}", t + timedelta(seconds=i), p) for i, p in enumerate(paths)]
            for a in assets:
                add_signatures(a)
            clusters = cluster_assets(assets)
            sizes = sorted(len(c.assets) for c in clusters)
            self.assertEqual(sizes, [1, 3])
            big = max(clusters, key=lambda c: len(c.assets))
            self.assertEqual({a.uuid for a in big.assets}, {"a0", "a1", "a2"})

    def test_empty(self):
        self.assertEqual(cluster_assets([]), [])


if __name__ == "__main__":
    unittest.main()
