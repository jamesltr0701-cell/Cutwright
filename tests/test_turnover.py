"""Local simulation only. No running Resolve session, actual video or network."""
from pathlib import Path
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(os.environ.get("CUTWRIGHT_SKILL", Path(__file__).resolve().parents[1]/"skill/cutwright"))
sys.path.insert(0,str(ROOT/"scripts"))
from turnover import assemble, capture, checksum, digest
from fake_resolve import Resolve
from test_director_cut import put
from rough_cut import load


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.resolve = Resolve(load(ROOT/"references/example.json"))
        self.project = self.resolve.project
        self.timeline = self.project.original
        self.a,self.b,_ = self.project.pool.clips
        self.takes = []
        for i,clip in enumerate((self.a,self.b)):
            file = self.root/("take"+str(i))
            file.write_bytes(bytes([i,8]))
            clip.properties.update({"File Path":str(file),"Proxy Media Path":""})
            self.takes.append(dict(id=file.name,resource=file.name,gu="GU1",
                path=file.name,sha256=checksum(file),selected=(i==0),decision="review 3"))
        put(self.timeline,"V1",self.a,0,0,24)
        put(self.timeline,"A1",self.a,0,0,24)
        put(self.timeline,"V2",self.b,0,0,24)
        self.timeline.disabled.add(("video",2))
        self.spec = dict(project="demo/v1",project_id=self.project.identity,
                         base_id=self.timeline.identity,basis="cut review 3")
        self.ledger()
        self.capture()

    def pin(self,name,obj):
        p = self.root/name
        p.write_text(json.dumps(obj))
        return dict(path=name,sha256=checksum(p))

    def ledger(self):
        self.spec["takes"] = self.pin("takes.json",dict(project="demo/v1",takes=self.takes))

    def capture(self):
        self.doc = capture(self.resolve,self.project.identity,self.timeline.identity)
        self.freeze()

    def freeze(self):
        for key,part in (("base_sha256","snapshot"),("inventory_sha256","inventory")):
            self.spec[key] = self.doc[key] = digest(self.doc[part])

    def check(self):
        return assemble(self.root,self.doc,self.spec)

    def test_usage(self):
        result = self.check()
        self.assertEqual(self.project.writes,[])
        self.assertFalse(result["can_submit"])
        details = result["turnover"]
        self.assertEqual(details["issues"],[])
        self.assertEqual(details["enabled"],["take0"])
        self.assertEqual(details["disabled"],["take1"])
        self.assertIsNone(details["master_sha256"])
        self.assertEqual(len(result["edit"]["bindings"]),2)

    def test_wrong_version(self):
        self.spec["base_id"] = "other"
        self.assertRaises(ValueError,self.check)

    def test_changed_timing(self):
        self.doc["snapshot"]["duration"] += 1
        self.assertRaises(ValueError,self.check)

    def test_changed_proxy_fact(self):
        self.doc["inventory"][self.a.identity]["proxy"] = True
        self.assertRaises(ValueError,self.check)

    def test_unknown_and_attached_proxy(self):
        del self.a.properties["Proxy Media Path"]
        self.capture()
        self.assertEqual(self.check()["turnover"]["enabled"],[])
        self.a.properties["Proxy Media Path"]="test"
        self.capture()
        self.assertEqual(self.check()["turnover"]["enabled"],[])

    def test_ambiguous_take(self):
        self.takes[1]["path"]=self.takes[0]["path"]
        self.ledger()
        self.assertRaises(ValueError,self.check)

    def test_out_of_range(self):
        self.doc["snapshot"]["items"][0]["rec"][1]=200000
        self.freeze()
        t=self.check()["turnover"]
        self.assertTrue(t["issues"])
        self.assertEqual(t["disabled"],["take1"])

    def test_bad_original_has_local_impact(self):
        (self.root/"take1").write_text("changed")
        t=self.check()["turnover"]
        self.assertEqual(t["enabled"],["take0"])
        self.assertEqual(t["disabled"],[])
        self.assertTrue(t["issues"])

    def test_stale_ledger(self):
        (self.root/"takes.json").write_text("{}")
        self.assertRaises(ValueError,self.check)

    def test_decision_not_a_placement(self):
        self.takes[1]["selected"]=True
        self.ledger()
        t=self.check()["turnover"]
        self.assertEqual(t["selected"],["take0","take1"])
        self.assertEqual(t["enabled"],["take0"])
        self.assertTrue(t["issues"])

    def test_master_and_mix(self):
        ref = self.pin("output",{"demo":1})
        self.spec["export"]=dict(ref,timeline_sha256=self.spec["base_sha256"],basis="render log")
        report = dict(timeline_sha256=self.spec["base_sha256"],master_sha256=ref["sha256"],
                      status="DIFF_CHECKED",errors=[],listen=["overlap@10"],
                      master=dict(lufs=-18,dbtp=-3,lra=7))
        self.spec["mix"]=self.pin("mix.json",report)
        t=self.check()["turnover"]
        self.assertFalse(t["issues"])
        self.assertEqual(t["mix"]["playback"],"unreviewed")
        self.assertEqual(t["mix"]["listen"],["overlap@10"])
        report["master_sha256"]="stale"
        self.spec["mix"]=self.pin("mix.json",report)
        self.assertIsNone(self.check()["turnover"]["mix"])
        (self.root/"output").write_text("replaced")
        t=self.check()["turnover"]
        self.assertIsNone(t["master_sha256"])
        self.assertEqual(t["enabled"],["take0"])

    def test_unapproved_file(self):
        self.spec["export"]=dict(self.pin("output",{}),timeline_sha256="old",basis="log")
        self.assertIsNone(self.check()["turnover"]["master_sha256"])

    def test_exchange_pins(self):
        from turnover import exchange
        a = self.pin("capture.json",self.doc)
        b = self.pin("spec.json",self.spec)
        doc = exchange(self.root, self.root/a["path"], self.root/b["path"])
        self.assertEqual(doc["edit"]["snapshot"]["sha256"],a["sha256"])
        self.assertEqual(doc["edit"]["snapshot_sha256"]["sha256"],b["sha256"])
        self.assertEqual(doc["takes"]["sha256"],self.spec["takes"]["sha256"])

    def test_cli_no_overwrite(self):
        self.pin("spec.json",self.spec)
        self.pin("capture.json",self.doc)
        cmd=[sys.executable,"-B",str(ROOT/"scripts/turnover.py"),"assemble",
             "capture.json","spec.json","--out","usage.json"]
        for status in (0,2):
            p=subprocess.run(cmd,cwd=self.root,capture_output=True,text=True)
            self.assertEqual(p.returncode,status,p.stdout+p.stderr)
            self.assertFalse(json.loads(p.stdout)["can_submit"])


if __name__=="__main__":
    unittest.main()
