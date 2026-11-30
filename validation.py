"""Validate editable values before a transaction commits."""
import inspect
import math
import audio
from dsp import FX
from instruments import PRESETS,validate_patch

def num(x,a,b,integer=False):
    if (not isinstance(x,int if integer else (float,int)) or isinstance(x,bool) or not math.isfinite(x) or not a<=x<=b):
        raise ValueError(f"Expected {'integer' if integer else 'number'} between {a} and {b}, got {x!r}")
EFFECT_PARAMETERS = {
    "gain":{"gain"}, "eq":{"cutoff","gain"}, "lowpass":{"cutoff"}, "highpass":{"cutoff"},
    "bandpass":{"cutoff"}, "delay":{"seconds","feedback"}, "echo":{"seconds","feedback"},
    "reverb":{"feedback"}, "chorus":{"feedback"}, "flanger":{"feedback"}, "phaser":{"rate"},
    "tremolo":{"rate","depth"}, "distortion":{"drive"}, "saturation":{"drive"},
    "bitcrush":{"bits"}, "compressor":{"threshold","ratio"}, "limiter":{"ceiling"},
    "gate":{"threshold"}, "width":{"width"},
}

def check_parameters(kind,params):
    valid = EFFECT_PARAMETERS[kind] | {"mix","bypass"}
    if set(params)-valid:
        raise ValueError(f"{kind} accepts: {', '.join(sorted(valid))}")
    if "bypass" in params and not isinstance(params["bypass"],bool):
        raise ValueError("bypass must be boolean")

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
    num(d["seed"],-2**53,2**53,True)
    if not isinstance(d["title"],str) or not isinstance(d["metadata"],dict):
        raise ValueError("Expected a text title and metadata object")
    for label,points in (("tempos",d["tempos"]),("meters",d["meters"])):
        if not points or points[0][0]!=0 or [x[0] for x in points]!=sorted(set(x[0] for x in points)):
            raise ValueError(f"{label} must begin at zero and increase")
        for point in points:
            num(point[0],0,40000)
            if label=="meters":
                num(point[1],1,255,True)
                if point[2] not in (1,2,4,8,16,32): raise ValueError("Invalid meter denominator")
    for span in [*d["sections"].values(),*([d["loop"]] if d["loop"] else [])]:
        if not 0<=span[0]<span[1]<=40000: raise ValueError("Invalid timeline region")
    for beat in d["markers"].values(): num(beat,0,40000)
    num(d["master"],0,8); chain(d["master_fx"])
    patches=PRESETS|d["instruments"]
    for p in d["instruments"].values():
        validate_patch(p)
        bounds={"sweep":(-96,96),"cutoff":(1,96000),"velocity_filter":(-1,8),"lfo_rate":(0,200),
                "vibrato":(0,24),"detune":(-2400,2400)}
        for key,(lo,hi) in bounds.items():
            if key in p: num(p[key],lo,hi)
        for osc in p["oscillators"]:
            for key,limits in {"gain":(-8,8),"ratio":(.001,128),"pulse":(.001,.999),"fm":(0,100),
                    "fm_ratio":(.001,128),"ring":(0,128),"am":(0,1),"am_rate":(0,2000)}.items():
                if key in osc: num(osc[key],*limits)
            if osc["wave"]=="table":
                for v in osc["table"]: num(v,-1,1)
        for route in p.get("modulation",[]):
            num(route["depth"],-48,48); num(route.get("rate",5),0,200)
        env=p.get("envelope",[])
        if env and [x for x,y in env]!=sorted(set(x for x,y in env)): raise ValueError("Envelope times must increase")
        num(p.get("resonance",0),0,1); num(p.get("spread",0),0,1)
        for z in p.get("zones",[]):
            a=d["assets"][z["asset"]]; num(z["root"],0,127)
            if "loop" in z:
                l,r=z["loop"]
                if not 0<=l<r<=a["frames"]/a["rate"]: raise ValueError("Invalid sample loop")
    count=0
    for tr in d["tracks"].values():
        if not isinstance(tr["group"],str) or not all(isinstance(tr[k],bool) for k in ("mute","solo","mono")): raise ValueError("Invalid track group or switch")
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
