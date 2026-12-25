from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"skill/cutwright/scripts"))
from mix import audit, measure


def example():
    t = dict(project_id="show",base_id="director",settings="locked",start_tc="01:00:00:00",
             fps="24", duration=48, tracks={}, items=[], sources={"m":{"signature":"source"}},
             progressive=True, origin=86400,markers=None)
    d = dict(timeline=t,mix_items=[])
    for index, a, b in [(1,0,24),(2,24,48)]:
        lane = "A"+str(index)
        t["tracks"][lane] = dict(name="Voice "+lane,enabled=True)
        t["items"].append(dict(track=lane, name="Line", media="m",rec=[a,b],src=[a,b],speed=100,enabled=True))
        d["mix_items"].append([index,"Voice "+lane,"Line",a,b,dict(FadeIn=0,FadeOut=0),0,True])
    return d


class Tests(unittest.TestCase):
    def setUp(self):
        self.old = example()
        self.new = deepcopy(self.old)
        self.new["timeline"]["base_id"] = "mix"

    def check(self):
        return audit(self.new, ["A1","A2"], self.old)

    def test_straight(self):
        self.assertEqual(self.check()["errors"],[])
        self.assertEqual(self.check()["continuous"],1)

    def test_split(self):
        self.old["timeline"]["items"].pop()
        self.old["timeline"]["items"][0].update(rec=[0,48],src=[0,48])
        self.old["mix_items"].pop()
        self.old["mix_items"][0][4]=48
        self.assertEqual(self.check()["errors"],[])

    def test_fades(self):
        self.new["mix_items"][0][5]["FadeOut"]=2
        self.assertIn("fade_without_overlap@24",self.check()["errors"])
        self.new["mix_items"][1][5]["FadeIn"]=2
        self.assertEqual(self.check()["faded"],1)
        self.old["mix_items"]=deepcopy(self.new["mix_items"])
        self.assertEqual(self.check()["errors"],[])
        self.assertIn("fade_without_overlap@24",self.check()["listen"])
        self.new["mix_items"][1][5]["FadeIn"]=0
        self.assertIn("director_fade_changed",self.check()["errors"])

    def test_overlap(self):
        self.new["timeline"]["items"][1].update(rec=[22,48],src=[22,48])
        self.new["mix_items"][1][3]=22
        self.assertIn("duplicate@22",self.check()["errors"])
        for d in (self.old,self.new):
            d["timeline"]["sources"]["n"]={"signature":"other"}
            d["timeline"]["items"][1]["media"]="n"
            d["mix_items"][0][5]["FadeOut"]=2
        self.assertEqual(self.check()["errors"],[])
        self.assertIn("overlap@22",self.check()["listen"])

    def test_mute_and_picture(self):
        self.new["timeline"]["tracks"]["A1"]["enabled"]=False
        self.new["timeline"]["settings"]="changed"
        self.assertIn("source_or_mute_changed@0",self.check()["errors"])
        self.assertIn("picture_clock_or_marks_changed",self.check()["errors"])

    def test_incomplete(self):
        self.new["mix_items"].pop()
        with self.assertRaises(KeyError):
            self.check()

    def test_sparse_effect(self):
        t = self.new["timeline"]
        t["tracks"]["A3"]=dict(name="Bell",enabled=True)
        t["sources"]["bell"]=dict(signature="bell",source_file="bell.wav")
        t["items"].append(dict(track="A3",name="Strike",media="bell",rec=[0,48],src=[0,48],speed=100,enabled=True))
        self.new["mix_items"].append([3,"Bell","Strike",0,48,dict(FadeIn=0,FadeOut=0),0,True])
        with patch("mix.sparse",return_value=True):
            self.assertIn("sparse_full_length_effect@A3",audit(self.new,[],self.old,["A3"])["errors"])

    def test_measurement(self):
        with patch("mix.ffmpeg",return_value="Summary: I: -18.0 LUFS LRA: 7.0 LU Peak: -2.1 dBFS"):
            self.assertEqual(measure("ffmpeg","demo")["dbtp"],-2.1)
