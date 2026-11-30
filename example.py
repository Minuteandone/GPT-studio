"""Lily Relay. Build, inspect and revise a short piece for a jumping pond creature."""
import argparse
import json
import math
from array import array
from pathlib import Path
import audio
from studio import Project
from inspect_audio import compare

def compose(directory):
    directory=Path(directory); directory.mkdir(parents=True,exist_ok=True)
    source=directory/"droplet.wav"
    # Original decaying chirp; this file also demonstrates importing an external recording.
    sr=11025
    samples=array("f")
    for i in range(sr//4):
        t=i/sr; v=.42*math.sin(2*math.pi*(780*t-1000*t*t))*math.exp(-24*t)
        samples.extend((v,v))
    audio.wav(source,sr,samples)
    p=Project(114,16000,17,"Lily Relay")
    with p.transaction():
        p.settings(metadata={"meter_note":"All beat positions are quarter notes.","composer":"GPT Studio demo"})
        p.instrument("Reed lights","marimba",oscillators=[{"wave":"sine","gain":1},{"wave":"sine","gain":.25,"ratio":3.98}],
                     adsr=[.003,.27,.12,.13])
        p.track("Reeds","Reed lights")
        p.melody("Reeds","D5:.75 A4:.25 F5:.5 -:.5 E5:.5 D5:.5 A4:1",name="Leap")
        p.variation("Leap","Answer",transpose=2)
        p.place("Reeds","Answer",4)
        p.track("Roots","bass",mono=True)
        p.melody("Roots","D2:.75 -:.25 A2:.5 C3:.5 D3:1 A2:1",name="Roots A",repeat=2)
        p.track("Mist","pad")
        p.progression("Mist",[["D3","m7"],["G3","major"]],name="Mist chords")
        p.drums("Pulse","X... ..o. x... ....",repeat=2)
        p.drums("Ticks","..x. ..x. ..x. .oX.",kit="hat",repeat=2)
        p.import_audio("Droplet",source)
        p.audio_clip("Pond","Droplet",3.75,name="Splash",fade_out=.03,semitones=-3)
        p.copy_clip("Pond","Splash","Splash two",7.75)
        p.bus("Cavern",.35)
        p.effect("Cavern","delay",seconds=.198,feedback=.5)
        p.mix("Reeds",sends={"Cavern":.38},volume=.76,pan=-.18)
        p.mix("Mist",volume=.31,pan=.18); p.mix("Pulse",volume=.65); p.mix("Ticks",volume=.38,pan=.27)
        p.automate("Reeds","pan",[[0,-.24],[4,.22],[8,-.18]])
        p.effect("master","limiter",ceiling=.94)
        p.section("Call",0,4); p.section("Answer",4,8); p.loop(0,8)
        p.marker("jump",.75); p.marker("land",1.5); p.marker("second jump",4.75)
        p.tempo(4,120)
    p.save(directory/"lily-relay.gstudio")
    return p

def demo(directory):
    d=Path(directory); compose(d)
    p=Project.load(d/"lily-relay.gstudio"); p.wav(d/"lily-relay.wav"); p.midi(d/"lily-relay.mid")
    p.preview(d/"session.png","contact",width=420,height=160)
    (d/"timing.json").write_text(json.dumps(p.timing(),indent=2))
    (d/"inspection.json").write_text(json.dumps(p.inspect(),indent=2))
    p.stems(d/"stems",rate=11025)
    updated=Project.load(d/"lily-relay.gstudio")
    target=updated.data["patterns"]["Answer"]["notes"][1]["id"]
    updated.edit_note("Answer",target,pitch="B4",velocity=.98)
    updated.save(d/"revision.gstudio")
    diff=compare(p,updated)
    (d/"revision-summary.json").write_text(json.dumps(diff,indent=2))
    assert diff["changed_stems"]==["Reeds"]
    # A video animator at 12 fps can use these frame indices directly.
    (d/"jumps-12fps.json").write_text(json.dumps({name:round(m["seconds"]*12) for name,m in p.timing()["markers"].items()},indent=2))

if __name__=="__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("output",nargs="?",default="lily-relay")
    demo(parser.parse_args().output)
