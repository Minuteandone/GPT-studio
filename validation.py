"""Validate editable values before a transaction commits."""
import inspect
import math
import audio
from dsp import FX
from instruments import PRESETS,validate_patch

def num(x,a,b,integer=False):
    if (not isinstance(x,int if integer else (float,int)) or isinstance(x,bool) or not math.isfinite(x) or not a<=x<=b):
        raise ValueError(f"Expected {'integer' if integer else 'number'} between {a} and {b}, got {x!r}")
def chain(items):
    ids=set()
    limits=dict(mix=(0,1),cutoff=(1,96000),seconds=(.0001,5),feedback=(-.99,.99),threshold=(.000001,2),
                ratio=(1,100),drive=(0,50),width=(0,4),gain=(0,12),depth=(0,1),rate=(0,100),bits=(1,24),ceiling=(.001,1))
    for f in items:
        if f["id"] in ids or f["kind"] not in FX: raise ValueError("Invalid or duplicate effect")
        ids.add(f["id"])
        for k,v in f.items():
            if k in limits: num(v,*limits[k],integer=k=="bits")
            elif k not in ("id","kind","bypass"): raise ValueError("Unknown effect parameter "+k)

def check(d):
    num(d["master"],0,8); chain(d["master_fx"])
    patches=PRESETS|d["instruments"]
    for p in d["instruments"].values():
        validate_patch(p)
        num(p.get("resonance",0),0,1); num(p.get("spread",0),0,1)
        for z in p.get("zones",[]):
            a=d["assets"][z["asset"]]; num(z["root"],0,127)
            if "loop" in z:
                l,r=z["loop"]
                if not 0<=l<r<=a["frames"]/a["rate"]: raise ValueError("Invalid sample loop")
    count=0
    for tr in d["tracks"].values():
        num(tr["voices"],1,128,True); chain(tr["fx"])
        if tr["kind"] not in ("instrument","audio","drum"): raise ValueError("Invalid track type")
        for value in tr["sends"].values(): num(value,0,8)
        for key,points in tr["automation"].items():
            limits={"volume":(0,8),"pan":(-1,1),"pitch":(-48,48)}.get(key,(0,1) if key.endswith(".mix") else (1,96000))
            for beat,v in points: num(beat,0,40000); num(v,*limits)
        for c in tr["clips"].values():
            num(c["repeat"],1,256,True); num(c["at"],0,40000)
            if c.get("instrument") and c["instrument"] not in patches: raise ValueError("Unknown clip instrument")
            if c["type"]=="audio":
                a=d["assets"][c["source"]]; e=c["edits"]; length=a["frames"]/a["rate"]
                inspect.signature(audio.edit).bind(None,1,1,stretch=c["stretch"],**e)
                if not 0<=e.get("start",0)<e.get("end",length)<=length+1e-9: raise ValueError("Invalid source offsets")
                num(e.get("semitones",0),-48,48); num(e.get("loop",1),1,256,True)
                for f in ("fade_in","fade_out"): num(e.get(f,0),0,300)
                if e.get("channel","stereo") not in ("mono","left","right","stereo"): raise ValueError("Invalid channel")
            else:
                notes=d["patterns"][c["source"]]["notes"]; count+=len(notes)*c["repeat"]
                for n in notes: num(n["pitch"]+c["transpose"],0,127)
    if count>200000: raise ValueError("Too many expanded notes")
    for p in d["patterns"].values():
        ids=set()
        for n in p["notes"]:
            if n["id"] in ids: raise ValueError("Duplicate note ID")
            ids.add(n["id"])
            if n.get("instrument") and n["instrument"] not in patches: raise ValueError("Unknown note instrument")
            num(n.get("bend",0),-96,96); num(n.get("vibrato",0),0,24)
    for b in d["buses"].values(): chain(b["fx"]); num(b["gain"],0,8)
