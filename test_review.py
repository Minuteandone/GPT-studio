import copy
import tempfile
import unittest
from pathlib import Path
from studio import Project

class TesterFeedback(unittest.TestCase):
    def setUp(self):
        self.p=Project(rate=8000)
        self.p.instrument("Wing","flute",vibrato=2)
        self.p.track("Lead","Wing")
        self.p.melody("Lead","A4:1",name="Call")
        self.id=self.p.events()[0]["id"]

    def test_vibrato_override_roundtrip(self):
        p=self.p
        inherited=p.render()
        p.edit_note("Call",self.id,vibrato=0)
        straight=p.render()
        self.assertNotEqual(inherited,straight)
        p.instrument("Wing","flute",vibrato=3)
        self.assertEqual(straight,p.render())
        p.edit_note("Call",self.id,vibrato=None)
        self.assertNotEqual(inherited,p.render())
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"w.gstudio"; p.save(f); self.assertEqual(p.render(),Project.load(f).render())

    def test_final_ceiling(self):
        p=self.p; p.settings(master=8); p.effect("master","limiter",ceiling=.2)
        self.assertAlmostEqual(max(map(abs,p.render())),.2,places=6)
        self.assertAlmostEqual(max(map(abs,p.render(tracks="Lead"))),.2,places=6)

    def test_mixer_namespace_and_effect_capabilities(self):
        p=self.p; p.bus("Room"); fx=p.effect("Lead","gain",gain=.5)
        for fn in [lambda:p.track("Room"),lambda:p.bus("Lead"),lambda:p.track("master"),lambda:p.bus("master"),
                   lambda:p.duplicate_track("Lead","Room"),lambda:p.effect("Lead","gain",bits=4),
                   lambda:p.edit_effect("Lead",fx,cutoff=300),lambda:p.automate("Lead",fx+".cutoff",[[0,300]])]:
            before=copy.deepcopy(p.data)
            with self.assertRaises(ValueError): fn()
            self.assertEqual(before,p.data)

    def test_remove_undo_and_references(self):
        p=self.p; p.section("Intro",0,2); p.marker("Jump",1)
        fx=p.effect("Lead","lowpass",id="Air"); p.automate("Lead",fx+".cutoff",[[0,900]])
        for kind,name,owner in [("section","Intro",None),("marker","Jump",None),("automation","Air.cutoff","Lead"),
                               ("note",self.id,"Call"),("effect",fx,"Lead"),("clip",p.events()[0]["clip"],"Lead"),
                               ("track","Lead",None)]:
            before=copy.deepcopy(p.data); p.remove(kind,name,owner); self.assertNotEqual(before,p.data)
            if kind=="effect": self.assertFalse(p.data["tracks"]["Lead"]["automation"])
            self.assertTrue(p.undo()); self.assertEqual(before,p.data)
        with self.assertRaises(ValueError): p.remove("pattern","Call")
        p.remove("pattern","Call",cascade=True); self.assertFalse(p.events())
        p.undo(); self.assertEqual(len(p.events()),1)

    def test_rename_keeps_sound_and_bindings(self):
        p=self.p; p.drums("Noise","X.x.",kit="hat"); p.bus("Space")
        p.mix("Lead",sends={"Space":.2}); fx=p.effect("Lead","lowpass"); p.automate("Lead",fx+".cutoff",[[0,900]])
        old=p.render(); p.rename("bus","Space","Room"); p.rename("instrument","Wing","Bellwing")
        p.rename("pattern","Call","Moon call"); p.rename("effect",fx,"Filter","Lead"); p.rename("track","Noise","Ticks")
        self.assertEqual(old,p.render()); self.assertIn("Filter.cutoff",p.data["tracks"]["Lead"]["automation"])

    def test_summary_and_preview_labels(self):
        from unittest.mock import patch
        from inspect_audio import compare
        from visuals import Chart,draw
        p=self.p
        p.place("Lead","Call",at=2,repeat=2,name="Moon")
        q=Project(rate=8000)
        q.data=copy.deepcopy(p.data)
        q.edit_note("Call",self.id,pitch=72)
        diff=compare(p,q,merge_gap=.1,exact=False)
        self.assertNotIn("changed_seconds",diff)
        self.assertGreaterEqual(diff["exact_interval_count"],len(diff["grouped_seconds"]))
        self.assertTrue(diff["grouped_seconds"])
        with patch.object(Chart,"label",autospec=True) as labels:
            draw(p,"arrangement",None,0,None,640,220,8000,"volume")
            self.assertTrue({"Call","1 Moon","2 Moon"} <= {c.args[3] for c in labels.call_args_list})
            for legend in (True,False):
                labels.reset_mock()
                draw(p,"spectrogram",None,0,1,420,160,8000,"volume",legend)
                self.assertEqual("-65 TO 0 DB" in [c.args[3] for c in labels.call_args_list],legend)
