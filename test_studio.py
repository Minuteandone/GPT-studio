import copy
import json
import math
import shutil
import subprocess
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
import audio,dsp,music
from instruments import PRESETS
from inspect_audio import measure,compare
from midi_io import read
from studio import Project

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.dir=Path(self.tmp.name)
    def score(self):
        p=Project(120,8000)
        p.melody("Keys","A4:.5 -:.5 C5+E5:1",name="Line")
        return p

    def test_theory(self):
        self.assertEqual(music.pitch("Bb5"),82)
        self.assertEqual(music.pitch("440Hz"),69)
        self.assertEqual(music.chord("D3","minor"),[50,53,57])
        self.assertEqual(music.arpeggio([60,64],2),[60,64,72,76])
        self.assertAlmostEqual(music.hz(music.pitch("F#3")),184.997,places=2)

    def test_tempo_meter_and_sync(self):
        p=self.score(); p.tempo(4,60); p.meter(4,3,4); p.section("B",4,10); p.marker("land",7)
        self.assertEqual([p.bar(i) for i in range(1,5)],[0,4,7,10])
        self.assertEqual(p.time(7),5); self.assertEqual(p.beat(5),7)
        self.assertEqual(p.timing()["markers"]["land"]["seconds"],5)

    def test_envelope_and_frequency(self):
        self.assertAlmostEqual(dsp.envelope(.025,.5,[.05,.1,.4,.2]),.5)
        self.assertAlmostEqual(dsp.envelope(.6,.5,[.05,.1,.4,.2]),.2)
        p=Project(120,8000); p.instrument("tone",oscillators=[dict(wave="sine")],adsr=[.001,0,1,.01])
        p.track("A","tone"); p.melody("A","A4:2")
        r=measure(p.render(),8000); self.assertAlmostEqual(r["estimated"]["fundamental_hz"],440,delta=12)
        self.assertEqual(r["measured"]["clipped_frames"],0)

    def test_presets_and_determinism(self):
        for name,patch in PRESETS.items():
            n=dict(pitch=55,velocity=.8); a=dsp.voice(patch,n,.07,4000,440,17,{})
            self.assertTrue(all(math.isfinite(x) for x in a),name); self.assertGreater(max(a),.001,name)
            self.assertEqual(a,dsp.voice(patch,n,.07,4000,440,17,{}),name)

    def test_all_effects(self):
        sr=4000; buf=audio.zeros(sr*2); buf[0]=1; buf[2]=-.51
        for kind in dsp.FX:
            f=dict(kind=kind,id="a"); b=dsp.effects(buf,sr,[f])
            self.assertEqual(len(b),len(buf)); self.assertTrue(all(math.isfinite(x) for x in b))
            self.assertEqual(buf,dsp.effects(buf,sr,[dict(f,bypass=True)]))
        delayed=dsp.effects(buf,sr,[dict(kind="delay",id="a",seconds=.1,feedback=.4)])
        self.assertAlmostEqual(delayed[800],.4,places=4)
        self.assertLessEqual(max(dsp.effects(buf,sr,[dict(kind="limiter",id="l",ceiling=.5)])),.5)

    def test_history_persistence_and_atomic_batch(self):
        p=self.score(); before=copy.deepcopy(p.data); n=p.events()[0]
        with self.assertRaises(ValueError):
            p.batch([dict(op="mix",track="Keys",volume=.1),dict(op="edit_note",pattern="Line",id=n["id"],velocity=2)])
        self.assertEqual(p.data,before)
        old=p.render(); p.edit_note("Line",n["id"],pitch="A3"); changed=p.render()
        f=self.dir/"a.gstudio"; p.save(f); loaded=Project.load(f); self.assertEqual(loaded.render(),changed)
        self.assertTrue(loaded.undo()); self.assertEqual(loaded.render(),old)
        self.assertTrue(loaded.redo()); self.assertEqual(loaded.render(),changed)

    def test_cache_and_selective_diff(self):
        p=self.score(); p.melody("Bass","A2:2",name="B"); p.render(); p.render()
        self.assertEqual(p.last_render["track_cache_hits"],2)
        q=self.score(); q.melody("Bass","A2:2",name="B"); p.edit_note("Line",p.events("Keys")[0]["id"],pitch=68); p.render()
        self.assertEqual(p.last_render["track_cache_hits"],1)
        diff=compare(p,q); self.assertEqual(diff["changed_stems"],["Keys"]); self.assertEqual(len(diff["note_changes"]),1)

    def test_routing_automation_loop(self):
        p=self.score(); p.bus("Mute",0); p.mix("Keys",bus="Mute")
        self.assertFalse(any(p.render())); p.mix("Keys",bus="")
        p.automate("Keys","volume",[[0,0],[1,0],[2,1]])
        b=p.render(); self.assertFalse(any(b[:8000])); self.assertTrue(any(b[8000:]))
        p.loop(1,2); self.assertEqual(len(p.render(loop=True)),8000)
        self.assertEqual(music.curve([[0,1],[4,0]],1,0),.75)

    def test_wav_edits_sample_and_splits(self):
        path=self.dir/"test.wav"; sr=8000
        raw=array("f",(q for i in range(1600) for q in (i/3200,i/6400)))
        audio.wav(path,sr,raw); rate,buf=audio.read_wav(path)
        self.assertEqual(rate,sr); self.assertAlmostEqual(buf[-2],raw[-2],places=4)
        rev=audio.edit(buf,sr,sr,reverse=True); self.assertEqual(rev[0],buf[-2])
        self.assertEqual(len(audio.edit(buf,sr,sr,stretch=2,semitones=3)),2*len(buf))
        p=Project(rate=sr); p.import_audio("Ramp",path); p.audio_clip("Audio","Ramp",name="clip")
        initial=p.render(dry=True); p.split_audio("Audio","clip",.2,"split"); self.assertEqual(p.render(dry=True),initial)
        p.join_audio("Audio","clip","split","joined")
        self.assertLess(max(abs(a-b) for a,b in zip(p.render(dry=True),initial)),.0001)
        p.instrument("Sampler",zones=[dict(asset="Ramp",root=60,low=0,high=127)])
        p.track("Mel","Sampler"); p.melody("Mel","C4",name="N"); self.assertGreater(max(p.render(tracks="Mel")),.001)

    def test_midi_roundtrip_external(self):
        p=self.score(); p.tempo(1,90); p.marker("blink",1); p.meter(0,3,4)
        path=self.dir/"song.mid"; p.midi(path); other=read(path)
        self.assertEqual([(e["pitch"],e["at"],e["duration"]) for e in p.events()],[(e["pitch"],e["at"],e["duration"]) for e in other.events()])
        self.assertAlmostEqual(other.time(3),p.time(3),places=5)
        self.assertEqual(other.data["meters"],[[0,3,4]])
        self.assertEqual(other.data["markers"],{"blink":1})
        if shutil.which("file"):
            self.assertIn("MIDI",subprocess.check_output(["file",str(path)],text=True))
        wavefile=self.dir/"a.wav"; p.wav(wavefile)
        with wave.open(str(wavefile)) as f: self.assertEqual(f.getnchannels(),2); self.assertEqual(f.getframerate(),8000)

    def test_silence_and_peak(self):
        b=array("f",[0,0]*400+[1.5,-1.5]*400)
        r=measure(b,4000)["measured"]; self.assertEqual(r["clipped_frames"],400)
        self.assertEqual(r["silence_seconds"],[[0,.1]]); self.assertEqual(r["dc_offset"],[.75,-.75])

    def test_invalid_and_limits(self):
        p=self.score()
        for fn in [lambda:p.tempo(0,0),lambda:p.mix("Keys",pan=2),lambda:p.effect("Keys","compressor",ratio=0),
                   lambda:p.render(end=2000),lambda:p.note("Line",200,0)]:
            before=copy.deepcopy(p.data)
            with self.assertRaises(ValueError): fn()
            self.assertEqual(before,p.data)

    def test_visual_data(self):
        from visuals import draw,KINDS
        p=self.score(); p.drums("Drums","X.o.")
        for kind in KINDS:
            c=draw(p,kind,None,0,None,200,100,8000,"volume"); self.assertGreater(len(set(c.p)),4)
            self.assertEqual(len(c.p),200*100*3)
        out=self.dir/"roll.png"; p.preview(out); self.assertTrue(out.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_optional_accelerator(self):
        try: import numpy
        except ImportError: self.skipTest("optional NumPy unavailable")
        p=self.score(); p.bus("Return"); p.mix("Keys",sends={"Return":.3})
        a=p.render(); b=p.render(backend="numpy")
        self.assertLess(max(abs(x-y) for x,y in zip(a,b)),1e-6)

    def test_optional_compressed_audio(self):
        try: import soundfile
        except ImportError: self.skipTest("optional SoundFile unavailable")
        p=self.score(); f=self.dir/"render.flac"; p.export_audio(f)
        p.import_audio("Imported",f); self.assertEqual(p.data["assets"]["Imported"]["rate"],8000)

    def test_automation_and_modulation(self):
        p=self.score(); original=p.render()
        p.automate("Keys","pitch",[[0,0],[.25,12],[.5,0]])
        self.assertNotEqual(original,p.render())
        p.instrument("Mod",modulation=[{"source":"lfo","target":"pan","rate":4,"depth":.8}])
        p.mix("Keys",instrument="Mod",group="band"); p.group_mix("band",volume=.6)
        fx=p.effect("Keys","tremolo"); changed=p.render(); p.edit_effect("Keys",fx,bypass=True)
        self.assertNotEqual(changed,p.render())

    def test_metered_pattern_variation_and_arranging(self):
        p=Project(); p.track("Keys"); p.progression("Keys",[["D3","minor"],["G3","7"]],beats=2,name="Chords")
        p.variation("Chords","Octave",transpose=12,humanize=.02,seed=5)
        self.assertEqual(p.data["patterns"]["Octave"]["notes"][1]["pitch"],65)
        p.section("Verse",0,4); p.marker("hop",1); p.arrange_section("Verse",8,duplicate=True)
        self.assertEqual(len(p.events()),14); self.assertIn(9,p.data["markers"].values())

    def test_midi_running_status_vel_zero_and_channels(self):
        import struct
        from midi_io import vlq
        body=bytes([0,144,60,100])+vlq(240)+bytes([64,80])+vlq(240)+bytes([60,0,0,64,0,0,255,47,0])
        f=self.dir/"r.mid"; f.write_bytes(b"MThd"+struct.pack(">IHHH",6,0,1,480)+b"MTrk"+struct.pack(">I",len(body))+body)
        p=read(f); e=p.events(); self.assertEqual([(n["at"],n["duration"]) for n in e],[(0,1),(.5,.5)])
        f.write_bytes(f.read_bytes()[:-3])
        with self.assertRaises(ValueError): read(f)

    def test_sample_asset_bundle_and_slices(self):
        p=Project(rate=8000); path=self.dir/"sample.wav"; audio.wav(path,8000,array("f",[.3,-.3]*800))
        p.import_audio("one",path); p.instrument("Keys",zones=[dict(asset="one",root=64)])
        f=self.dir/"inst.json"; p.export_asset("instrument","Keys",f)
        q=Project(rate=8000); q.import_asset("Portable",f); q.track("P","Portable"); q.melody("P","E4")
        self.assertTrue(any(q.render()))
        q.slice_sample("Slice","one",[0,.05,.1],order=[1,0])
        self.assertEqual(q.data["tracks"]["Slice"]["clips"]["slice-1"]["edits"]["start"],.05)

    def test_failed_midi_and_patch_input(self):
        p=self.score(); before=copy.deepcopy(p.data)
        for bad in [lambda:p.meter(1,2.5,4),lambda:p.instrument("bad",detune=1e9),
                    lambda:p.instrument("bad",oscillators=[dict(wave="table",table=[None])])]:
            with self.assertRaises(ValueError): bad()
            self.assertEqual(p.data,before)

    def test_recipe_matches_python(self):
        import sys
        r=self.dir/"recipe.json"; out=self.dir/"project.gstudio"
        r.write_text(json.dumps({"project":{"rate":8000},"commands":[{"op":"melody","track":"Keys","sequence":"A4:.5 -:.5 C5+E5:1","name":"Line"}]}))
        subprocess.run([sys.executable,"-S",str(Path(__file__).with_name("cli.py")),"recipe",str(r),str(out)],check=True)
        self.assertEqual(Project.load(out).render(),self.score().render())
