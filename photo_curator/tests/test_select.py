import unittest
from datetime import datetime

from photo_curator.models import Asset, Cluster
from photo_curator.select import assign_decisions, summarize


def asset(uid, score, *, kind="photo", favorite=False, edited=False, analyzed=True):
    return Asset(
        pk=1, uuid=uid, filename=f"{uid}.jpg", date=datetime(2026, 12, 12, 19, 0),
        kind=kind, duration=0, width=4000, height=3000, lat=None, lon=None,
        favorite=favorite, edited=edited, screenshot=False, hidden=False,
        aesthetic=0.5, curation=0.2, iconic=0.0, face_area=0.0,
        analyzed=analyzed, score=score, phash=0, dhash=0, color=(0.0, 0.0, 0.0),
    )


class SelectTests(unittest.TestCase):
    def test_keeps_quota_across_clusters(self):
        a, b, c = asset("a", 0.9), asset("b", 0.8), asset("c", 0.7)
        clusters = [
            Cluster("c01-photo", "photo", [a]),
            Cluster("c02-photo", "photo", [b]),
            Cluster("c03-photo", "photo", [c]),
        ]
        assign_decisions([a, b, c], clusters, keep_photos=2)
        self.assertEqual({x.uuid for x in [a, b, c] if x.decision == "keep"}, {"a", "b"})
        self.assertEqual(c.decision, "trash")

    def test_duplicates_keep_best(self):
        best, worse = asset("best", 0.9), asset("worse", 0.4)
        cluster = Cluster("c01-photo", "photo", [best, worse])
        assign_decisions([best, worse], [cluster], keep_photos=3)
        self.assertEqual(best.decision, "keep")
        self.assertEqual(worse.decision, "trash")

    def test_favorite_protected_even_if_cluster_loses(self):
        a, fav = asset("a", 0.9), asset("fav", 0.1, favorite=True)
        clusters = [Cluster("c01-photo", "photo", [a]), Cluster("c02-photo", "photo", [fav])]
        assign_decisions([a, fav], clusters, keep_photos=2)
        self.assertEqual(a.decision, "keep")
        self.assertEqual(fav.decision, "protected")

    def test_unanalyzed_kept(self):
        a = asset("a", 0.0, analyzed=False)
        assign_decisions([a], [], keep_photos=3)
        self.assertEqual(a.decision, "unanalyzed")
        self.assertEqual(summarize([a])["unanalyzed"], 1)


if __name__ == "__main__":
    unittest.main()
