"""Editable oscillator recipes. All presets are synthesized from scratch."""
import copy
import math
WAVES={"sine","triangle","square","saw","pulse","noise","table"}
def osc(wave="sine",gain=1,ratio=1,**params):
    return dict(wave=wave,gain=gain,ratio=ratio,**params)
def patch(waves,adsr=(.008,.16,.65,.18),**settings):
    return dict(oscillators=waves,adsr=list(adsr),**settings)

PRESETS={
 "piano":patch([osc(),osc("triangle",.32,2),osc("sine",.15,3)],(.003,.45,.2,.18)),
 "electric":patch([osc("sine",fm=1.4,fm_ratio=2)],(.005,.6,.3,.3)),
 "bell":patch([osc(),osc("sine",.45,2.71),osc("sine",.19,5.4)],(.003,.8,.08,.55)),
 "marimba":patch([osc(),osc("sine",.32,4)],(.002,.17,.04,.12)),
 "strings":patch([osc("saw",.65),osc("saw",.32,1.004)],(.1,.25,.76,.3),cutoff=1700),
 "pad":patch([osc("triangle"),osc("sine",.4,.5)],(.19,.4,.8,.5),unison=2,detune=9,spread=.7),
 "brass":patch([osc("saw"),osc("pulse",.35,pulse=.33)],(.05,.2,.65,.12),cutoff=1250),
 "reed":patch([osc("square",.7),osc("sine",.3,3)],(.04,.18,.7,.12),cutoff=1700),
 "flute":patch([osc(),osc("noise",.017)],(.05,.12,.8,.12),vibrato=.09),
 "pluck":patch([osc("triangle"),osc("saw",.17)],(.002,.2,.04,.08)),
 "lead":patch([osc("saw"),osc("square",.22)],cutoff=2300),
 "bass":patch([osc("triangle"),osc("sine",.35,.5)],(.005,.13,.62,.08)),
 "organ":patch([osc(),osc("sine",.7,2),osc("sine",.23,3),osc("sine",.15,4)]),
 "chip":patch([osc("pulse",pulse=.25)],(.002,.05,.75,.04)),
 "air":patch([osc("noise",.3),osc("sine",.2)],(.25,.3,.65,.45),cutoff=1000),
 "glass":patch([osc("table",table=[0,.8,1,.2,-.6,-.2,-1,-.4],ring=.5)],(.008,.4,.25,.35)),
 "kick":patch([osc()],(.001,.12,0,.04),sweep=22),
 "snare":patch([osc("noise",.9),osc("triangle",.4)],(.001,.12,0,.035),cutoff=5400),
 "hat":patch([osc("noise")],(.001,.045,0,.015),filter="highpass",cutoff=4100),
 "tom":patch([osc(),osc("triangle",.2,1.6)],(.002,.21,0,.06),sweep=6),
 "clap":patch([osc("noise",am=.7,am_rate=36)],(.003,.15,0,.04),filter="bandpass",cutoff=1700),
}
def preset(name): return copy.deepcopy(PRESETS[name])

def validate_patch(p):
    a,d,s,r=p["adsr"]
    if not all(0<=x<=12 for x in (a,d,r)) or not 0<=s<=1: raise ValueError("Invalid ADSR")
    if not 1<=p.get("unison",1)<=8 or not isinstance(p.get("unison",1),int): raise ValueError("unison must be 1..8")
    if not 1<=len(p["oscillators"])<=16: raise ValueError("Use 1..16 oscillators")
    for o in p["oscillators"]:
        if o["wave"] not in WAVES: raise ValueError("Unknown oscillator: "+o["wave"])
        if o["wave"]=="table" and not o.get("table"): raise ValueError("Wavetable is empty")
        if o.get("ratio",1)<=0: raise ValueError("Oscillator ratio must be positive")
    if p.get("filter","lowpass") not in ("lowpass","bandpass","highpass"): raise ValueError("Invalid filter")
    for route in p.get("modulation",[]):
        if route["source"] not in ("lfo","velocity","envelope") or route["target"] not in ("pitch","gain","cutoff","pan") or not math.isfinite(route["depth"]):
            raise ValueError("Invalid modulation source, target or depth")
    for k,v in p.items():
        if k not in {"oscillators","adsr","modulation","zones","envelope","sweep","cutoff","filter","resonance","velocity_filter","lfo_rate","vibrato","unison","spread","detune"}:
            raise ValueError("Unknown patch property "+k)
    for x,y in p.get("envelope",[]):
        if not 0<=x<=1 or not 0<=y<=4: raise ValueError("Envelope points use normalized time and gain")
