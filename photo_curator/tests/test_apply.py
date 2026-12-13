import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from photo_curator.apply import _eligible, apply_plan


def make_library(root: Path) -> Path:
    lib = root / "Test.photoslibrary"
    (lib / "database").mkdir(parents=True)
    db = lib / "database" / "Photos.sqlite"
    con = sqlite3.connect(db)
    con.execute(
        """CREATE TABLE ZASSET (
            Z_PK INTEGER PRIMARY KEY, ZUUID TEXT, ZDATECREATED REAL, ZKIND INTEGER,
            ZHIDDEN INTEGER, ZTRASHEDSTATE INTEGER, ZFAVORITE INTEGER,
            ZADJUSTMENTSSTATE INTEGER, ZISDETECTEDSCREENSHOT INTEGER
        )"""
    )
    rows = [
        ("ok", 0, 0, 0, 0),
        ("fav", 0, 1, 0, 0),
        ("edited", 0, 0, 1, 0),
        ("hidden", 1, 0, 0, 0),
        ("shot", 0, 0, 0, 1),
    ]
    for i, (uuid, hidden, favorite, edited, shot) in enumerate(rows, start=1):
        con.execute(
            "INSERT INTO ZASSET VALUES (?,?,?,?,?,?,?,?,?)",
            (i, uuid, 1000.0, 0, hidden, 0, favorite, edited, shot),
        )
    con.commit()
    con.close()
    return lib


class ApplyTests(unittest.TestCase):
    def test_only_clean_assets_are_eligible(self):
        with tempfile.TemporaryDirectory() as td:
            lib = make_library(Path(td))
            plan = {
                "library": str(lib),
                "decisions": [
                    {"uuid": "ok", "decision": "trash"},
                    {"uuid": "fav", "decision": "trash"},
                    {"uuid": "edited", "decision": "trash"},
                    {"uuid": "hidden", "decision": "trash"},
                    {"uuid": "shot", "decision": "trash"},
                    {"uuid": "missing", "decision": "trash"},
                    {"uuid": "ok", "decision": "keep"},
                ],
            }
            ok, skipped = _eligible(plan, lib)
            self.assertEqual(ok, ["ok"])
            reasons = {s["uuid"]: s["reason"] for s in skipped}
            self.assertIn("favorite", reasons["fav"])
            self.assertIn("edited", reasons["edited"])
            self.assertIn("hidden", reasons["hidden"])
            self.assertIn("screenshot", reasons["shot"])
            self.assertIn("not found", reasons["missing"])

    def test_dry_run_does_not_mutate(self):
        with tempfile.TemporaryDirectory() as td:
            lib = make_library(Path(td))
            plan_path = Path(td) / "plan.json"
            plan_path.write_text(json.dumps({
                "library": str(lib),
                "decisions": [{"uuid": "ok", "decision": "trash"}],
            }))
            result = apply_plan(plan_path, mode="album", yes=False)
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["eligible"], 1)
            self.assertEqual(list(Path(td).glob("applied-*.json")), [])


if __name__ == "__main__":
    unittest.main()
