"""Offline continuity checks. No network, account or studio database."""
import json
import tempfile
import unittest
from pathlib import Path

import environment_bible as env
from make_pack import generate, pack_prompts, resume
from preview_story import sample


class EnvironmentTests(unittest.TestCase):
    def story(self):
        return sample(dict(plan=dict(count=13),part_number=1,total_parts=1))

    def test_scoped_changes_and_return(self):
        p=self.story()
        p["sets"]["Cabin"]="Interior cabin, ferry upper deck"
        p["environment_profiles"]["Cabin"]={k:"cabin "+k for k in env.FIELDS}
        p["shots"][0]["end_changes"]["weather"]="Heavy fog"
        p["shots"][1]["location"]="Cabin"
        p["shots"][2]["end_changes"]={"time_of_day":"Night"}
        p["environment_bible"]=saved=env.build(p,42)
        first=saved["shots"]["shot_01"]
        self.assertNotEqual(first["opening"],first["closing"])
        self.assertEqual(first["closing"],saved["shots"]["shot_03"]["opening"])
        self.assertEqual(saved["closing_state"]["Pier"]["time_of_day"],"Night")
        self.assertNotIn("Heavy fog",saved["closing_state"]["Cabin"].values())
        p["cast"]={"Mira":"older sister","Kit":"little brother"}
        for s in p["shots"]:
            s["action"]=s["motion"]
        prompts,tasks=pack_prompts(p,42)
        self.assertIn("Heavy fog",prompts.split("## Part B")[1])
        self.assertIn("Interior cabin",tasks[2][2])
        self.assertNotIn("Interior cabin",tasks[3][2])
        self.assertIn("Heavy fog",tasks[3][2])
        away=self.story()
        away["sets"]["Pier"]="Replace pier with a castle"
        away["environment_profiles"]["Pier"]["dimensions"]="100 km"
        second=env.build(away,42,[p])
        self.assertEqual(second["locations"],saved["locations"])
        self.assertEqual(second["shots"]["shot_01"]["opening"],saved["closing_state"]["Pier"])
        self.assertNotIn("castle",away["sets"]["Pier"])

    def test_reject_geometry_changes_and_incomplete_profiles(self):
        p=self.story()
        p["shots"][0]["scene_changes"]={"windows":"new skylight"}
        with self.assertRaises(ValueError):
            env.build(p,4)
        p=self.story()
        del p["environment_profiles"]["Pier"]["materials"]
        with self.assertRaises(ValueError):
            env.build(p,4)

    def test_plates_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def build():
                generate(root/"sample.db",root/"packs",sample,mock=True,mode="silent",
                         prompts_only=True,parts=2,duration=60,tone="quiet")
            build()
            first=next(x for x in (root/"packs").glob("episode_1_*") if x.is_dir())
            path=first/"environment_bible.json"
            data=json.loads(path.read_text(encoding="utf8"))
            ref=data["locations"]["Pier"]["reference"]
            (first/ref).write_bytes(b"test plate")
            build()
            second=next(x for x in (root/"packs").glob("episode_2_*") if x.is_dir())
            self.assertEqual((second/ref).read_bytes(),b"test plate")
            (second/ref).write_bytes(b"approved second plate")
            resume(root/"sample.db",root/"packs",2,prompts_only=True)
            self.assertEqual((second/ref).read_bytes(),b"approved second plate")
            path.write_text("{}")
            with self.assertRaises(ValueError):
                env.save(first,data,[],"test")
            self.assertEqual(path.read_text(),"{}")


if __name__=="__main__":
    unittest.main()
