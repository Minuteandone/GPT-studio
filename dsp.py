"""Deterministic voices and serial stereo effect chains."""
import math
import random
from array import array
from audio import zeros,interp
from music import hz,curve
TAU=2*math.pi
FX={"gain","eq","lowpass","highpass","bandpass","delay","echo","reverb","chorus","flanger","phaser","tremolo","distortion","saturation","bitcrush","compressor","limiter","gate","width"}
def envelope(t,length,adsr):
    a,d,s,r=adsr
    u=min(t,length)
    level=u/a if a and u<a else 1-(1-s)*min(1,max(0,u-a)/max(.000001,d))
    return level*(max(0,1-(t-length)/max(.000001,r)) if t>length else 1)

def wave(kind,p,o,rng):
    p%=1
    if kind=="sine": return math.sin(TAU*p)
    if kind=="triangle": return 1-4*abs(p-.5)
    if kind=="saw": return 2*p-1
    if kind in ("square","pulse"): return 1 if p<o.get("pulse",.5) else -1
    if kind=="noise": return rng.uniform(-1,1)
    table=o["table"]; x=p*len(table); i=int(x)
    return table[i]*(1-x+i)+table[(i+1)%len(table)]*(x-i)

def voice(p,n,length,sr,tuning,seed,assets):
    adsr=p["adsr"]; count=max(1,round((length+adsr[3])*sr))
    if count>8_000_000: raise ValueError("Voice exceeds budget")
    out=zeros(count*2); freq=hz(n["pitch"],tuning)
    vel=n["velocity"]; rng=random.Random(seed)
    oscillators=p["oscillators"]; voices=p.get("unison",1)
    zones=[z for z in p.get("zones",[]) if z.get("low",0)<=n["pitch"]<=z.get("high",127)]
    for v in range(voices):
        side=0 if voices==1 else 2*v/(voices-1)-1
        pan=side*p.get("spread",0); detune=2**(side*p.get("detune",0)/1200)
        phase=low=band=0.; idx=0.
        for i in range(count):
            t=i/sr; u=min(1,t/max(length,1/sr))
            bend=n.get("bend",0)*u+p.get("sweep",0)*math.exp(-t*28)
            bend+=n.get("vibrato",p.get("vibrato",0))*math.sin(TAU*p.get("lfo_rate",5)*t)
            env=envelope(t,length,adsr)
            if n.get("pitch_curve"): bend+=curve(n["pitch_curve"],t,0)
            mods={"pitch":0.,"gain":1.,"cutoff":1.,"pan":pan}
            for route in p.get("modulation",[]):
                source=route["source"]
                value=vel if source=="velocity" else env if source=="envelope" else math.sin(TAU*route.get("rate",5)*t)
                mods[route["target"]]+=route["depth"]*value
            pitchmod=2**((bend+mods["pitch"])/12)*detune
            if zones:
                z=zones[0]; rate,buf=assets[z["asset"]]
                if "loop" in z:
                    a,b=z["loop"]
                    if idx>=b*rate: idx=a*rate+(idx-a*rate)%((b-a)*rate)
                left,right=interp(buf,idx,0),interp(buf,idx,1)
                idx+=rate/sr*2**((n["pitch"]-z["root"])/12)*pitchmod
            else:
                val=0.
                for o in oscillators:
                    q=phase*o.get("ratio",1)
                    if o.get("fm"): q+=o["fm"]*math.sin(TAU*q*o.get("fm_ratio",2))/TAU
                    w=wave(o["wave"],q,o,rng)
                    if o.get("ring"): w*=math.sin(TAU*phase*o["ring"])
                    if o.get("am"): w*=1-o["am"]*.5*(1-math.sin(TAU*t*o.get("am_rate",5)))
                    val+=o.get("gain",1)*w
                if "cutoff" in p:
                    f=min(.85,2*math.sin(math.pi*min(sr*.14,max(10,p["cutoff"]*mods["cutoff"]*(1+p.get("velocity_filter",0)*vel)))/sr))
                    low+=f*band; high=val-low-(1.4-p.get("resonance",0))*band; band+=f*high
                    val={"lowpass":low,"highpass":high,"bandpass":band}[p.get("filter","lowpass")]
                left=right=val
            phase+=freq*pitchmod/sr
            gain=env*vel*.32/voices*max(0,mods["gain"])
            pan_now=max(-1,min(1,mods["pan"]))
            if "envelope" in p: gain*=curve(p["envelope"],u,1)
            out[2*i]+=gain*left*(1-max(0,pan_now)); out[2*i+1]+=gain*right*(1+min(0,pan_now))
    return out

def effects(buf,sr,chain,beat=None,automation=None):
    for fx in chain:
        if fx.get("bypass"): continue
        kind=fx["kind"]
        if kind not in FX: raise ValueError("Unknown effect: "+kind)
        old=buf; buf=array("f",old)
        low=[0.,0.]; prev=[0.,0.]; peak=0.
        delay=fx.get("seconds",.23); feedback=fx.get("feedback",.35)
        if kind in ("delay","echo","reverb","chorus","flanger") and not 0<delay<=5: raise ValueError("delay seconds must be in (0,5]")
        for i in range(len(buf)//2):
            t=i/sr
            def param(name,default):
                pts=(automation or {}).get(fx["id"]+"."+name)
                return curve(pts,beat(i),default) if pts else fx.get(name,default)
            mix=param("mix",1); cutoff=param("cutoff",1500)
            alpha=1-math.exp(-TAU*min(.49*sr,max(1,cutoff))/sr) if kind in ("eq","lowpass","bandpass","highpass") else 0
            for ch in (0,1):
                k=2*i+ch; x=old[k]; y=x
                if kind=="gain": y=x*fx.get("gain",1)
                elif kind in ("eq","lowpass","highpass","bandpass"):
                    low[ch]+=alpha*(x-low[ch]); high=x-low[ch]
                    prev[ch]+=(1-math.exp(-TAU*max(1,cutoff/3)/sr))*(low[ch]-prev[ch])
                    y={"eq":x+(fx.get("gain",1)-1)*low[ch],"lowpass":low[ch],"highpass":high,"bandpass":low[ch]-prev[ch]}[kind]
                elif kind in ("delay","echo","reverb","chorus","flanger"):
                    offsets=([.031,.053,.071] if kind=="reverb" else
                             [.018+.005*math.sin(TAU*.8*t+ch)] if kind=="chorus" else
                             [.003+.002*math.sin(TAU*.45*t)] if kind=="flanger" else [delay])
                    for offset in offsets:
                        j=i-max(1,round(offset*sr))
                        if j>=0: y+=buf[2*j+ch]*feedback/len(offsets)
                elif kind=="phaser":
                    a=.5+.35*math.sin(TAU*t*fx.get("rate",.6))
                    q=-a*x+low[ch]+a*prev[ch]; low[ch],prev[ch]=x,q; y=(x+q)*.6
                elif kind=="tremolo": y=x*(1-fx.get("depth",.5)*(.5+.5*math.sin(TAU*t*fx.get("rate",5))))
                elif kind in ("distortion","saturation"): y=math.tanh(x*fx.get("drive",3))
                elif kind=="bitcrush":
                    steps=2**fx.get("bits",6); y=round(x*steps)/steps
                elif kind=="compressor":
                    peak=max(abs(x),peak*.999); threshold=fx.get("threshold",.3)
                    if peak>threshold: y*= (threshold+(peak-threshold)/fx.get("ratio",4))/peak
                elif kind=="limiter": y=max(-fx.get("ceiling",.96),min(fx.get("ceiling",.96),x))
                elif kind=="gate": y=x if abs(x)>=fx.get("threshold",.015) else 0
                elif kind=="width":
                    mid=(old[2*i]+old[2*i+1])/2; y=mid+(x-mid)*fx.get("width",1.3)
                buf[k]=x+(y-x)*mix
    return buf

EFFECT_PRESETS={
    "pond echo":{"kind":"delay","seconds":.22,"feedback":.35,"mix":.6},
    "small room":{"kind":"reverb","feedback":.55,"mix":.45},
    "soft drive":{"kind":"saturation","drive":1.8,"mix":.5},
    "level peaks":{"kind":"limiter","ceiling":.95},
    "gentle compression":{"kind":"compressor","threshold":.32,"ratio":2.5,"mix":.8},
    "wide chorus":{"kind":"chorus","feedback":.6,"mix":.75},
}
