import unittest
from datetime import datetime, timedelta

from photo_curator.events import segment_events
from photo_curator.models import Asset


def asset(uuid, dt, lat=None, lon=None, kind="photo"):
    return Asset(
        pk=1, uuid=uuid, filename=f"{uuid}.jpg", date=dt, kind=kind, duration=0,
        width=4000, height=3000, lat=lat, lon=lon, favorite=False, edited=False,
        screenshot=False, hidden=False, aesthetic=0.5, curation=0.2, iconic=0.0,
        face_area=0.0,
    )


class EventTests(unittest.TestCase):
    def test_gap_splits(self):
        t = datetime(2026, 12, 12, 19, 0)
        assets = [asset("a", t), asset("b", t + timedelta(minutes=5)),
                  asset("c", t + timedelta(minutes=30)), asset("d", t + timedelta(minutes=33))]
        events = segment_events(assets, gap_minutes=20)
        self.assertEqual(len(events), 2)
        self.assertEqual([a.uuid for a in events[0].assets], ["a", "b"])
        self.assertEqual([a.uuid for a in events[1].assets], ["c", "d"])

    def test_gps_splits(self):
        t = datetime(2026, 12, 12, 19, 0)
        assets = [asset("a", t, lat=47.6, lon=-122.3),
                  asset("b", t + timedelta(minutes=2), lat=40.7, lon=-74.0)]
        events = segment_events(assets, gap_minutes=20)
        self.assertEqual(len(events), 2)

    def test_empty(self):
        self.assertEqual(segment_events([]), [])


if __name__ == "__main__":
    unittest.main()
