"""CPU offline mixdown with content-addressed, bounded track caches."""
import hashlib
import json
import math
import time
from array import array
from audio import zeros,edit
from dsp import voice,effects
from music import curve

def add(dst,src,start=0,gain=1,limit=None):
    count=min(len(src),len(dst)-2*start)
    if limit is not None: count=min(count,2*limit)
    for i in range(max(0,count)): dst[2*start+i]+=src[i]*gain

def render(p,rate=None,tracks=None,start=0,end=None,tail=.5,dry=False,loop=False,backend="python"):
    if backend not in ("python","numpy"): raise ValueError("Backend must be python or numpy")
    if backend=="numpy": import numpy as np
    tic=time.perf_counter(); d=p.data; sr=rate or d["rate"]
    if loop:
        if d["loop"] is None: raise ValueError("Define a loop region first")
        start,end=d["loop"]; tail=0
    stop=p.end() if end is None else end
    if not isinstance(sr,int) or not 4000<=sr<=96000 or not 0<=start<=stop or not 0<=tail<=10: raise ValueError("Invalid render range, rate or tail")
    n=round((p.time(stop)+(tail if end is None else 0))*sr)
    if n>min(300*sr,8_000_000): raise ValueError("Render exceeds five minutes or eight million frames")
    if isinstance(tracks,str): tracks=[tracks]
    names=list(d["order"] if tracks is None else tracks)
    if set(names)-set(d["tracks"]): raise ValueError("Unknown track")
    any_solo=tracks is None and any(t["solo"] for t in d["tracks"].values())
    mix=zeros(2*n); buses={}; assets=p.samples()
    cache_hits=0; voices_cached={}; voice_bytes=0
    def mix_add(dst,src,gain=1):
        if backend=="numpy":
            np.frombuffer(dst,dtype=np.float32)[:len(src)]+=np.frombuffer(src,dtype=np.float32)*gain
        else: add(dst,src,gain=gain)
    if n*8*(len(d["buses"])+4)>240_000_000: raise ValueError("Bus render exceeds memory budget")
    for name in names:
        tr=d["tracks"][name]
        if tr["mute"] or (any_solo and not tr["solo"]): continue
        events=p.events(name); patches={e["instrument"]:p.patch(e["instrument"]) for e in events}
        relevant={c["source"] for c in tr["clips"].values() if c["type"]=="audio"}
        relevant.update(z["asset"] for patch in patches.values() for z in patch.get("zones",[]))
        data=[name,tr,events,patches,[d["assets"][k] for k in sorted(relevant)],d["tempos"],d["seed"],d["tuning"],sr,n,dry]
        key=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).digest()
        if key in p._cache: buf=p._cache[key]; cache_hits+=1
        else:
            buf=zeros(2*n)
            # Each incoming note steals the oldest still-active voice when the limit is reached.
            active=[]; spans=[]
            for e in events:
                at=round(p.time(e["at"])*sr)
                if at>=n: break
                length=p.time(e["at"]+e["duration"])-p.time(e["at"])
                finish=at+round((length+patches[e["instrument"]]["adsr"][3])*sr)
                active=[idx for idx in active if spans[idx][3]>at]
                if len(active)>=(1 if tr["mono"] else tr["voices"]):
                    spans[active.pop(0)][3]=at
                active.append(len(spans)); spans.append([e,at,length,finish])
            for e,at,length,finish in spans:
                if finish<=at: continue
                note=dict(e)
                pts=tr["automation"].get("pitch")
                if pts:
                    breaks=sorted({e["at"],e["at"]+e["duration"]} |
                                  {b for b,v in pts if e["at"]<b<e["at"]+e["duration"]} |
                                  {b for b,v in d["tempos"] if e["at"]<b<e["at"]+e["duration"]})
                    note["pitch_curve"]=[[p.time(b)-p.time(e["at"]),curve(pts,b,0)] for b in breaks]
                seed=int.from_bytes(hashlib.blake2s((tr.get("seed_name",name)+e["id"]+str(d["seed"])).encode(),digest_size=4).digest(),"big")
                patch=patches[e["instrument"]]
                noisy=any(o["wave"]=="noise" for o in patch["oscillators"])
                vk=(e["instrument"],note["pitch"],note["velocity"],round(length*sr),note.get("bend"),note.get("vibrato"),seed if noisy else 0,repr(note.get("pitch_curve")))
                sound=voices_cached.get(vk)
                if sound is None:
                    sound=voice(patch,note,length,sr,d["tuning"],seed,assets)
                    if voice_bytes+len(sound)*4<12_000_000:
                        voices_cached[vk]=sound; voice_bytes+=len(sound)*4
                add(buf,sound,at,limit=finish-at)
            for c in tr["clips"].values():
                if c["type"]!="audio": continue
                ar,source=assets[c["source"]]
                clip=edit(source,ar,sr,stretch=c["stretch"],**c["edits"])
                at=round(p.time(c["at"])*sr)
                for i in range(c["repeat"]): add(buf,clip,at+i*len(clip)//2)
            if not dry:
                buf=effects(buf,sr,tr["fx"],lambda i:p.beat(i/sr),tr["automation"])
                volume=tr["volume"]; pan=tr["pan"]; autom=tr["automation"]
                for i in range(n):
                    if "volume" in autom or "pan" in autom:
                        b=p.beat(i/sr); volume=curve(autom.get("volume"),b,volume); pan=curve(autom.get("pan"),b,pan)
                    buf[2*i]*=volume*(1-max(0,pan)); buf[2*i+1]*=volume*(1+min(0,pan))
            while p._cache and sum(len(x)*4 for x in p._cache.values())+len(buf)*4>32_000_000: p._cache.pop(next(iter(p._cache)))
            if len(buf)*4<=32_000_000: p._cache[key]=buf
        if not dry and tr["bus"]:
            if tr["bus"] not in buses: buses[tr["bus"]]=zeros(2*n)
            mix_add(buses[tr["bus"]],buf)
        else: mix_add(mix,buf)
        if not dry:
            for bus,vol in tr["sends"].items():
                if bus not in buses: buses[bus]=zeros(2*n)
                mix_add(buses[bus],buf,gain=vol)
    for bus,src in buses.items():
        route=d["buses"][bus]; mix_add(mix,effects(src,sr,route["fx"]),gain=route["gain"])
    if not dry:
        if d["master"]!=1: mix=array("f",(v*d["master"] for v in mix))
        mix=effects(mix,sr,d["master_fx"])
    out=mix[2*round(p.time(start)*sr):]
    p.last_render=dict(elapsed_seconds=time.perf_counter()-tic,rate=sr,frames=len(out)//2,track_cache_hits=cache_hits,
                       track_cache_bytes=sum(4*len(v) for v in p._cache.values()))
    return out
