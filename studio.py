"""GPT Studio: an editable offline song. Time arguments are quarter-note beats."""
import base64
import copy
import hashlib
import io
import json
import math
import os
import random
import tempfile
import time
import zipfile
import zlib
from array import array
from functools import wraps
from pathlib import Path
import audio
import dsp
from instruments import PRESETS,preset,validate_patch
from version import __version__
from validation import EFFECT_PARAMETERS,check_parameters
from music import pitch,seconds,beat_at,curve,chord,scale,arpeggio

COMMANDS={}
def command(fn):
    COMMANDS[fn.__name__]=fn
    @wraps(fn)
    def change(self,*args,**kwargs):
        with self.transaction():
            return fn(self,*args,**kwargs)
    return change

def pack(value): return zlib.compress(json.dumps(value,separators=(",",":"),allow_nan=False).encode())
def unpack(data): return json.loads(zlib.decompress(data))

class Project:
    def __init__(self,bpm=120,rate=22050,seed=1,title="Untitled"):
        self.data=dict(version=1,title=title,metadata={},rate=rate,tuning=440,seed=seed,serial=0,
                       tempos=[[0,bpm]],meters=[[0,4,4]],tracks={},order=[],patterns={},instruments={},
                       sections={},markers={},assets={},buses={},loop=None,master=.8,master_fx=[])
        self._undo=[]; self._redo=[]; self._depth=0; self._cache={}; self._samples={}
        self.last_render={}; self.validate()

    from contextlib import contextmanager
    @contextmanager
    def transaction(self):
        outer=self._depth==0
        if outer: old=pack(self.data)
        self._depth+=1
        try:
            yield
            if outer:
                self.validate()
                self._undo.append(old); self._redo.clear()
                while len(self._undo)>32 or (len(self._undo)>1 and sum(map(len,self._undo))>16_000_000): self._undo.pop(0)
        except Exception:
            if outer: self.data=unpack(old)
            raise
        finally: self._depth-=1

    def validate(self):
        d=self.data
        if d["version"]!=1 or not isinstance(d["rate"],int) or not 4000<=d["rate"]<=96000 or not 200<=d["tuning"]<=900:
            raise ValueError("Invalid project version, sample rate or tuning")
        if not d["tempos"] or d["tempos"][0][0]!=0 or any(not 10<=b<=600 or a<0 for a,b in d["tempos"]):
            raise ValueError("Tempo must be 10..600 BPM and begin at beat zero")
        if len(d["tracks"])>64 or len(d["buses"])>32 or len(d["patterns"])>2048 or len(set(d["order"]))!=len(d["tracks"]) or set(d["order"])!=set(d["tracks"]):
            raise ValueError("Invalid track order or project size")
        for p in d["instruments"].values(): validate_patch(p)
        total=0
        for p in d["patterns"].values():
            total+=len(p["notes"])
            if not 0<p["length"]<=40000: raise ValueError("Pattern length must be positive")
            for n in p["notes"]:
                if not (0<=n["pitch"]<=127 and 0<=n["velocity"]<=1 and n["at"]>=0 and n["duration"]>0): raise ValueError("Invalid note")
        if total>100000: raise ValueError("Too many notes")
        for tr in d["tracks"].values():
            if not -1<=tr["pan"]<=1 or not 0<=tr["volume"]<=8: raise ValueError("Pan -1..1, volume 0..8")
            if tr["instrument"] not in (PRESETS|d["instruments"]): raise ValueError("Unknown instrument: "+tr["instrument"])
            if tr["bus"] and tr["bus"] not in d["buses"]: raise ValueError("Unknown bus")
            if set(tr["sends"])-set(d["buses"]): raise ValueError("Unknown return")
            for c in tr["clips"].values():
                if c["at"]<0 or not 1<=c["repeat"]<=256 or not .05<=c["stretch"]<=20: raise ValueError("Invalid clip position, repeat or stretch")
                if c["type"]=="pattern" and c["source"] not in d["patterns"]: raise ValueError("Unknown pattern")
                if c["type"]=="audio" and c["source"] not in d["assets"]: raise ValueError("Unknown audio")
        from validation import check
        check(d)
        if len(json.dumps(d,allow_nan=False))>48_000_000: raise ValueError("Project exceeds 48 MB")

    def _id(self,prefix):
        self.data["serial"]+=1
        return prefix+str(self.data["serial"])

    @command
    def settings(self,**values):
        if set(values)-{"tuning","master","seed","title","metadata","rate"}: raise ValueError("Unknown project setting")
        self.data.update(values)

    def _new_mixer_name(self,name):
        if not isinstance(name,str) or not name.strip() or name=="master" or name in self.data["tracks"] or name in self.data["buses"]:
            raise ValueError("Choose an unused track or bus name other than master")

    @command
    def track(self,name,instrument="piano",kind="instrument",mono=False,voices=24):
        self._new_mixer_name(name)
        if kind not in ("instrument","audio","drum") or not 1<=voices<=128:
            raise ValueError("Use a unique track and valid track type / voice limit")
        self.data["tracks"][name]=dict(kind=kind,instrument=instrument,mono=mono,voices=voices,volume=.8,pan=0,
                mute=False,solo=False,group="",bus="",sends={},fx=[],automation={},clips={})
        self.data["order"].append(name)
        return name

    @command
    def mix(self,track,**values):
        if set(values)-{"volume","pan","solo","mute","group","bus","sends","instrument","mono","voices"}: raise ValueError("Unknown mixer control")
        self.data["tracks"][track].update(values)

    @command
    def duplicate_track(self,source,name):
        self._new_mixer_name(name)
        self.data["tracks"][name]=copy.deepcopy(self.data["tracks"][source]); self.data["order"].append(name)

    @command
    def reorder(self,track,index):
        order=self.data["order"]; order.remove(track); order.insert(index,track)

    @command
    def bus(self,name,gain=1):
        self._new_mixer_name(name)
        self.data["buses"][name]={"gain":gain,"fx":[]}

    @command
    def instrument(self,name,base="piano",**parameters):
        p=self.patch(base); p.update(parameters); validate_patch(p); self.data["instruments"][name]=p

    def patch(self,name):
        if name in self.data["instruments"]: return copy.deepcopy(self.data["instruments"][name])
        return preset(name)

    @command
    def pattern(self,name,length=4):
        if name in self.data["patterns"]: raise ValueError("Pattern already exists")
        self.data["patterns"][name]={"length":length,"notes":[]}

    @command
    def note(self,pattern,p,at,duration=.5,velocity=.8,articulation="normal",bend=0,vibrato=None,instrument=None):
        gate={"normal":1,"staccato":.52,"tenuto":1.04,"accent":.95}[articulation]
        n=dict(id=self._id("n"),pitch=pitch(p,self.data["tuning"]),at=at,duration=duration*gate,
               velocity=min(1,velocity*1.15) if articulation=="accent" else velocity,bend=bend)
        if vibrato is not None: n["vibrato"]=vibrato
        if instrument: self.patch(instrument); n["instrument"]=instrument
        self.data["patterns"][pattern]["notes"].append(n)
        return n["id"]

    @command
    def place(self,track,pattern,at=0,repeat=1,stretch=1,transpose=0,name=None,instrument=None):
        name=name or self._id("c")
        clips=self.data["tracks"][track]["clips"]
        if name in clips: raise ValueError("Clip name in use")
        if instrument: self.patch(instrument)
        clips[name]=dict(type="pattern",source=pattern,at=at,repeat=repeat,stretch=stretch,transpose=transpose,instrument=instrument)
        return name

    @command
    def melody(self,track,sequence,step=.5,at=0,name=None,velocity=.8,repeat=1):
        """Space-separated pitches, rests (-), chords (C4+E4), optional :duration."""
        if track not in self.data["tracks"]: self.track(track)
        name=name or self._id("phrase"); self.pattern(name)
        pos=0
        for token in sequence.split():
            parts=token.split(":"); dur=float(parts[1]) if len(parts)==2 else step
            if dur<=0: raise ValueError("Note duration must be positive")
            if parts[0]!="-":
                for p in parts[0].split("+"): self.note(name,p,pos,dur,velocity)
            pos+=dur
        self.data["patterns"][name]["length"]=pos
        self.place(track,name,at,repeat)
        return name

    @command
    def drums(self,track,notation,kit="kick",step=.25,at=0,repeat=1,name=None):
        """x = hit, X = accent, o = ghost, . or - = rest."""
        if track not in self.data["tracks"]: self.track(track,kit,"drum")
        grid="".join(notation.split()); name=name or self._id("drums")
        self.pattern(name,len(grid)*step)
        for i,ch in enumerate(grid):
            if ch not in "xXo.-": raise ValueError("Use x X o . -")
            if ch in "xXo": self.note(name,{"kick":36,"snare":50,"hat":79,"tom":46,"clap":52}.get(kit,50),i*step,min(step,.3),{"x":.75,"X":1,"o":.35}[ch],instrument=kit)
        self.place(track,name,at,repeat); return name

    @command
    def variation(self,source,name,transpose=0,quantize=0,swing=0,humanize=0,seed=1):
        p=copy.deepcopy(self.data["patterns"][source])
        self.pattern(name,p["length"]); rng=random.Random(seed)
        for n in p["notes"]:
            n["id"]=self._id("n"); n["pitch"]+=transpose
            if quantize: n["at"]=round(n["at"]/quantize)*quantize
            if round(n["at"]/.5)%2: n["at"]+=swing*.5
            n["at"]=max(0,n["at"]+rng.uniform(-humanize,humanize))
        self.data["patterns"][name]=p

    @command
    def edit_note(self,pattern,id,**changes):
        if set(changes)-{"pitch","duration","at","velocity","bend","vibrato","instrument"}: raise ValueError("Unknown note property")
        if "pitch" in changes: changes["pitch"]=pitch(changes["pitch"],self.data["tuning"])
        for n in self.data["patterns"][pattern]["notes"]:
            if n["id"]==id:
                n.update(changes)
                if n.get("vibrato") is None: n.pop("vibrato",None)
                return
        raise ValueError("Unknown note ID")

    @command
    def edit_clip(self,track,id,**changes):
        c=self.data["tracks"][track]["clips"][id]
        allowed={"at","repeat","stretch","transpose","instrument","source"} if c["type"]=="pattern" else {"at","repeat","stretch","edits"}
        if set(changes)-allowed: raise ValueError("Unknown clip property")
        c.update(changes)

    @command
    def tempo(self,at,bpm):
        self.data["tempos"]=sorted([x for x in self.data["tempos"] if x[0]!=at]+[[at,bpm]])

    @command
    def meter(self,at,numerator,denominator):
        if at<0 or numerator<1 or denominator not in (1,2,4,8,16,32): raise ValueError("Invalid meter")
        self.data["meters"]=sorted([x for x in self.data["meters"] if x[0]!=at]+[[at,numerator,denominator]])

    @command
    def section(self,name,start,end):
        if not 0<=start<end<=40000: raise ValueError("Invalid section")
        self.data["sections"][name]=[start,end]

    @command
    def marker(self,name,beat):
        if not 0<=beat<=40000: raise ValueError("Invalid marker")
        self.data["markers"][name]=beat

    @command
    def loop(self,start,end):
        if not 0<=start<end: raise ValueError("Invalid loop")
        self.data["loop"]=[start,end]

    @command
    def arrange_section(self,name,to,duplicate=False):
        a,b=self.data["sections"][name]
        for tr in self.data["tracks"].values():
            for key,c in list(tr["clips"].items()):
                if a<=c["at"]<b:
                    if duplicate:
                        c=copy.deepcopy(c); tr["clips"][self._id("c")]=c
                    c["at"]+=to-a
        for k,v in list(self.data["markers"].items()):
            if a<=v<b: self.data["markers"][self._id(k) if duplicate else k]=to+v-a
        self.section(self._id(name) if duplicate else name,to,to+b-a)

    @command
    def effect(self,target,kind,id=None,**params):
        if kind not in dsp.FX: raise ValueError("Choose "+", ".join(sorted(dsp.FX)))
        chain=self.data["master_fx"] if target=="master" else (self.data["tracks"]|self.data["buses"])[target]["fx"]
        check_parameters(kind,params)
        id=id or self._id("fx")
        if any(f["id"]==id for f in chain): raise ValueError("Effect ID already used")
        chain.append(dict(params,kind=kind,id=id)); return id

    @command
    def automate(self,track,parameter,points):
        pts=sorted([list(p) for p in points])
        if not pts or len(set(a for a,b in pts))!=len(pts) or pts[0][0]<0: raise ValueError("Expected unique beat/value pairs")
        tr=self.data["tracks"][track]
        valid={"volume","pan","pitch"}|{fx["id"]+"."+p for fx in tr["fx"] for p in ({"mix","cutoff"} & (EFFECT_PARAMETERS[fx["kind"]]|{"mix"}))}
        if parameter not in valid: raise ValueError("Available automation: "+", ".join(sorted(valid)))
        tr["automation"][parameter]=pts

    @command
    def import_audio(self,name,path):
        if Path(path).suffix.lower()!=".wav":
            from soundfile import read
            values,rate=read(str(path),always_2d=True,dtype="float32")
            if values.shape[1] not in (1,2): raise ValueError("Expected mono or stereo audio")
            with tempfile.TemporaryDirectory() as directory:
                target=Path(directory)/"converted.wav"
                audio.wav(target,rate,array("f",values.repeat(2,axis=1).ravel() if values.shape[1]==1 else values.ravel()))
                return self.import_audio(name,target)
        raw=Path(path).read_bytes()
        if len(raw)>16_000_000: raise ValueError("Audio asset exceeds 16 MB")
        sr,buf=audio.read_wav(path)
        self.data["assets"][name]=dict(wav=base64.b64encode(raw).decode(),rate=sr,frames=len(buf)//2)

    def samples(self):
        import wave
        assets={}
        for name,a in self.data["assets"].items():
            key=hashlib.sha256(a["wav"].encode()).digest()
            if key not in self._samples:
                with tempfile.TemporaryDirectory() as d:
                    path=Path(d)/"asset.wav"; path.write_bytes(base64.b64decode(a["wav"]))
                    self._samples[key]=audio.read_wav(path)
            assets[name]=self._samples[key]
        return assets

    @command
    def audio_clip(self,track,asset,at=0,name=None,repeat=1,stretch=1,**edits):
        if track not in self.data["tracks"]: self.track(track,kind="audio")
        clips=self.data["tracks"][track]["clips"]; name=name or self._id("audio")
        if name in clips: raise ValueError("Clip name in use")
        clips[name]=dict(type="audio",source=asset,at=at,repeat=repeat,stretch=stretch,edits=edits)
        return name

    def events(self,track=None):
        result=[]; d=self.data
        for t in ([track] if track else d["order"]):
            for cid,c in d["tracks"][t]["clips"].items():
                if c["type"]!="pattern": continue
                p=d["patterns"][c["source"]]
                if len(result)+len(p["notes"])*c["repeat"]>200000: raise ValueError("Expanded note count exceeds budget")
                for r in range(c["repeat"]):
                    for n in p["notes"]:
                        e=dict(n,track=t,clip=cid,pattern=c["source"],iteration=r)
                        e.update(at=c["at"]+(r*p["length"]+n["at"])*c["stretch"],duration=n["duration"]*c["stretch"],
                                 pitch=n["pitch"]+c["transpose"],instrument=n.get("instrument") or c["instrument"] or d["tracks"][t]["instrument"])
                        result.append(e)
        return sorted(result,key=lambda n:(n["at"],n["track"],n["id"]))

    def time(self,beat): return seconds(self.data["tempos"],beat)
    def beat(self,t): return beat_at(self.data["tempos"],t)
    def end(self):
        end=max([0]+[b for a,b in self.data["sections"].values()]+list(self.data["markers"].values()))
        for tr in self.data["tracks"].values():
            for c in tr["clips"].values():
                if c["type"]=="pattern": end=max(end,c["at"]+self.data["patterns"][c["source"]]["length"]*c["repeat"]*c["stretch"])
                else:
                    a=self.data["assets"][c["source"]]; e=c["edits"]
                    dur=e.get("end",a["frames"]/a["rate"])-e.get("start",0)
                    end=max(end,self.beat(self.time(c["at"])+dur*c["stretch"]*c["repeat"]*e.get("loop",1)))
        return max(end,max((n["at"]+n["duration"] for n in self.events()),default=0))

    def timing(self):
        d=self.data; end=self.end(); bars=[]
        for i,(start,num,den) in enumerate(d["meters"]):
            stop=min(end,d["meters"][i+1][0]) if i+1<len(d["meters"]) else end
            b=start
            while b<stop:
                bars.append(dict(bar=len(bars)+1,beat=b,seconds=self.time(b),meter=[num,den])); b+=4*num/den
                if len(bars)>20000: raise ValueError("Too many bars")
        if end>40000: raise ValueError("Timing map too large")
        notes=[dict(n,seconds=self.time(n["at"]),end_seconds=self.time(n["at"]+n["duration"])) for n in self.events()]
        return dict(unit="quarter-note beats; seconds from project start",bars=bars,tempos=d["tempos"],meters=d["meters"],
                    beats=[self.time(i) for i in range(math.ceil(end))],notes=notes,accents=[n["seconds"] for n in notes if n["velocity"]>=.9],
                    sections={k:dict(beats=v,seconds=list(map(self.time,v))) for k,v in d["sections"].items()},
                    markers={k:dict(beat=v,seconds=self.time(v)) for k,v in d["markers"].items()})

    def undo(self): return self._restore(self._undo,self._redo)
    def redo(self): return self._restore(self._redo,self._undo)
    def _restore(self,a,b):
        if not a: return False
        b.append(pack(self.data)); self.data=unpack(a.pop()); return True

    def batch(self,commands):
        with self.transaction():
            for i,cmd in enumerate(commands):
                args=dict(cmd); op=args.pop("op")
                if op not in COMMANDS: raise ValueError(f"Command {i+1}: unknown operation {op}")
                getattr(self,op)(**args)

    def save(self,path):
        path=Path(path)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f: tmp=Path(f.name)
        try:
            with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as z:
                z.writestr("project.json",json.dumps(self.data,allow_nan=False))
                for stack,items in (("undo",self._undo),("redo",self._redo)):
                    for i,item in enumerate(items): z.writestr(f"{stack}/{i}",item)
            os.replace(tmp,path)
        finally: tmp.unlink(missing_ok=True)

    @classmethod
    def load(cls,path):
        p=cls()
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist())>96_000_000: raise ValueError("Project archive exceeds limit")
            p.data=json.loads(z.read("project.json")); p.validate()
            for name,items in (("undo",p._undo),("redo",p._redo)):
                for key in sorted([k for k in z.namelist() if k.startswith(name+"/")],key=lambda k:int(k.split("/")[1])): items.append(z.read(key))
        return p

    def export_asset(self,kind,name,path):
        if kind not in ("instrument","pattern"): raise ValueError("Choose instrument or pattern")
        data=self.patch(name) if kind=="instrument" else self.data["patterns"][name]
        instruments={n["instrument"]:self.patch(n["instrument"]) for n in data.get("notes",[]) if n.get("instrument")}
        zones=[z for patch in [data,*instruments.values()] for z in patch.get("zones",[])]
        assets={z["asset"]:self.data["assets"][z["asset"]] for z in zones}
        Path(path).write_text(json.dumps(dict(kind=kind,data=data,instruments=instruments,assets=assets),indent=2))

    @command
    def import_asset(self,name,path):
        doc=json.loads(Path(path).read_text()); key={"instrument":"instruments","pattern":"patterns"}[doc["kind"]]
        for table in ("assets","instruments"):
            for ident,value in doc.get(table,{}).items():
                if ident in self.data[table] and self.data[table][ident]!=value:
                    raise ValueError("Conflicting dependency "+ident)
                self.data[table][ident]=value
        self.data[key][name]=doc["data"]

    def render(self,**options):
        from render import render
        return render(self,**options)
    def wav(self,path,**options):
        audio.wav(path,options.get("rate") or self.data["rate"],self.render(**options))
    def midi(self,path):
        from midi_io import write
        write(self,path)
    def inspect(self,**options):
        from inspect_audio import report
        return report(self,**options)
    def preview(self,path,kind="roll",**options):
        from visuals import preview
        preview(self,path,kind,**options)

    def stems(self,directory,rate=None,dry=False):
        directory=Path(directory); directory.mkdir(exist_ok=True,parents=True); manifest={}
        for i,name in enumerate(self.data["order"]):
            file=f"track-{i+1:02}.wav"; self.wav(directory/file,rate=rate,tracks=[name],dry=dry); manifest[name]=file
        (directory/"tracks.json").write_text(json.dumps(manifest,indent=2))
        return manifest

    def instrument_preview(self,name,path,p="C4",duration=1,rate=22050):
        preview=Project(rate=rate,seed=self.data["seed"])
        preview.data["assets"]=copy.deepcopy(self.data["assets"])
        preview.instrument("Audition",**self.patch(name))
        preview.track("Preview","Audition"); preview.pattern("Note",duration)
        preview.note("Note",p,0,duration); preview.place("Preview","Note"); preview.wav(path)

    @command
    def copy_clip(self,track,id,name,at):
        tr=self.data["tracks"][track]
        if name in tr["clips"]: raise ValueError("Clip ID already used")
        tr["clips"][name]=dict(copy.deepcopy(tr["clips"][id]),at=at)

    @command
    def split_audio(self,track,id,at,name):
        """Split at an absolute beat; preserve offsets into the shared WAV asset."""
        tr=self.data["tracks"][track]; c=tr["clips"][id]; e=c["edits"]
        if c["type"]!="audio" or c["repeat"]!=1 or e.get("loop",1)!=1 or e.get("reverse") or e.get("remove_silence"):
            raise ValueError("Split requires a forward, single-pass audio clip")
        a=self.data["assets"][c["source"]]; pos=e.get("start",0)+(self.time(at)-self.time(c["at"]))/c["stretch"]
        if not e.get("start",0)<pos<e.get("end",a["frames"]/a["rate"]): raise ValueError("Split falls outside the clip")
        self.copy_clip(track,id,name,at)
        tr["clips"][name]["edits"].update(start=pos,fade_in=0); e.update(end=pos,fade_out=0)

    @command
    def join_audio(self,track,left,right,name):
        """Consolidate two clips to a new PCM asset, preserving edits and timeline gaps."""
        tr=self.data["tracks"][track]; clips=tr["clips"]; a,b=clips[left],clips[right]
        if name in clips or left==right or any(c["type"]!="audio" for c in (a,b)): raise ValueError("Expected two distinct audio clips and a new name")
        rate=self.data["rate"]; assets=self.samples(); origin=min(a["at"],b["at"])
        segments=[]
        for c in (a,b):
            sr,raw=assets[c["source"]]
            data=audio.edit(raw,sr,rate,stretch=c["stretch"],**c["edits"])
            for i in range(c["repeat"]):
                segments.append((round((self.time(c["at"])-self.time(origin))*rate)+i*len(data)//2,data))
        frames=max(k+len(s)//2 for k,s in segments)
        if frames>min(rate*300,8_000_000): raise ValueError("Joined clip exceeds budget")
        from render import add
        out=audio.zeros(frames*2)
        for k,s in segments: add(out,s,k)
        asset=self._id("joined")
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"join.wav"; audio.wav(path,rate,out); self.import_audio(asset,path)
        del clips[left],clips[right]
        return self.audio_clip(track,asset,origin,name=name)

    @command
    def crossfade(self,track,left,right,seconds=.05):
        clips=self.data["tracks"][track]["clips"]; a,b=clips[left],clips[right]
        if seconds<=0 or left==right or any(c["type"]!="audio" for c in (a,b)): raise ValueError("Expected two distinct audio clips")
        src=self.data["assets"][a["source"]]; e=a["edits"]
        length=(e.get("end",src["frames"]/src["rate"])-e.get("start",0))*a["stretch"]
        if a["repeat"]!=1 or b["repeat"]!=1 or a["edits"].get("loop",1)!=1 or b["edits"].get("loop",1)!=1:
            raise ValueError("Crossfade uses single-pass clips")
        second=self.data["assets"][b["source"]]; opts=b["edits"]
        right_length=(opts.get("end",second["frames"]/second["rate"])-opts.get("start",0))*b["stretch"]
        if seconds>min(length,right_length): raise ValueError("Crossfade exceeds clip length")
        a["edits"]["fade_out"]=seconds; b["edits"]["fade_in"]=seconds
        b["at"]=self.beat(self.time(a["at"])+length-seconds)

    @command
    def progression(self,track,chords,beats=4,at=0,name=None,arpeggiate=False):
        """Example chords: [["D3","minor"],["G3","7"]]."""
        if track not in self.data["tracks"]: self.track(track)
        name=name or self._id("progression"); self.pattern(name,len(chords)*beats)
        for i,(root,kind) in enumerate(chords):
            notes=chord(root,kind)
            for j,n in enumerate(notes):
                step=beats/len(notes)
                self.note(name,n,i*beats+(j*step if arpeggiate else 0),step if arpeggiate else beats)
        self.place(track,name,at); return name

    def bar(self,number,offset=0):
        if not isinstance(number,int) or number<1: raise ValueError("Bars are numbered from one")
        remaining=number-1; meters=self.data["meters"]
        for i,(a,num,den) in enumerate(meters):
            size=num*4/den
            if i+1==len(meters): return a+remaining*size+offset
            bars=math.ceil((meters[i+1][0]-a)/size)
            if remaining<bars: return a+remaining*size+offset
            remaining-=bars

    def stats(self):
        return dict(tracks=len(self.data["tracks"]),patterns=len(self.data["patterns"]),notes=len(self.events()),
                    seconds=self.time(self.end()),sample_rate=self.data["rate"],project_json_bytes=len(json.dumps(self.data)),
                    undo_bytes=sum(map(len,self._undo)),last_render=self.last_render)

    @command
    def group_mix(self,group,**controls):
        members=[k for k,v in self.data["tracks"].items() if v["group"]==group]
        if not members: raise ValueError("Group has no tracks")
        for name in members: self.mix(name,**controls)

    @command
    def edit_effect(self,target,id,**parameters):
        chain=self.data["master_fx"] if target=="master" else (self.data["tracks"]|self.data["buses"])[target]["fx"]
        for f in chain:
            if f["id"]==id:
                if "id" in parameters or "kind" in parameters: raise ValueError("Cannot replace effect identity")
                check_parameters(f["kind"],parameters)
                f.update(parameters); return
        raise ValueError("Unknown effect ID")

    def export_audio(self,path,**options):
        if Path(path).suffix.lower()==".wav": return self.wav(path,**options)
        import soundfile
        import numpy
        frames=numpy.frombuffer(self.render(**options),dtype=numpy.float32).reshape(-1,2)
        soundfile.write(str(path),frames,options.get("rate") or self.data["rate"])

    @command
    def slice_sample(self,track,asset,boundaries,at=0,order=None,spacing=.5,name="slice"):
        """Lay out slices from source-time boundaries (seconds) on a beat grid."""
        if len(boundaries)<2 or boundaries!=sorted(set(boundaries)) or spacing<=0:
            raise ValueError("Use increasing slice boundaries and positive beat spacing")
        indices=list(range(len(boundaries)-1)) if order is None else order
        for j,i in enumerate(indices):
            if not isinstance(i,int) or not 0<=i<len(boundaries)-1: raise ValueError("Slice index out of range")
            self.audio_clip(track,asset,at+j*spacing,name=f"{name}-{j+1}",start=boundaries[i],end=boundaries[i+1])

    def freeze(self,track,rate=None):
        """Warm the content-addressed cache for the current full-length processed stem."""
        self.render(tracks=[track],rate=rate); return dict(self.last_render)

    @command
    def effect_preset(self,target,preset,id=None,**overrides):
        params=dict(dsp.EFFECT_PRESETS[preset],**overrides)
        return self.effect(target,id=id,**params)

    @command
    def change_instrument(self,track,section,instrument):
        """Override instrument for clips starting inside a named section."""
        self.patch(instrument); a,b=self.data["sections"][section]
        for clip in self.data["tracks"][track]["clips"].values():
            if clip["type"]=="pattern" and a<=clip["at"]<b: clip["instrument"]=instrument

    def _chain(self,owner):
        if owner=="master":
            return self.data["master_fx"]
        return (self.data["tracks"]|self.data["buses"])[owner]["fx"]

    @command
    def remove(self,kind,name,owner=None,cascade=False):
        """Remove a named component. Supply its track, pattern or mixer owner for local IDs."""
        d=self.data
        if kind=="note":
            notes=d["patterns"][owner]["notes"]
            for index,note in enumerate(notes):
                if note["id"]==name:
                    del notes[index]
                    return
            raise ValueError("Unknown note: "+name)
        if kind in ("clip","automation"):
            table="clips" if kind=="clip" else "automation"
            del d["tracks"][owner][table][name]
        elif kind=="effect":
            chain=self._chain(owner)
            for index,fx in enumerate(chain):
                if fx["id"]==name:
                    del chain[index]
                    if owner in d["tracks"]:
                        auto=d["tracks"][owner]["automation"]
                        for key in (name+".mix",name+".cutoff"):
                            auto.pop(key,None)
                    return
            raise ValueError("Unknown effect: "+name)
        elif kind=="pattern":
            uses=[(tr["clips"],key) for tr in d["tracks"].values() for key,c in tr["clips"].items()
                  if c["type"]=="pattern" and c["source"]==name]
            if uses and not cascade: raise ValueError("Pattern has placements. Set cascade=True to remove them.")
            for clips,key in uses: del clips[key]
            del d["patterns"][name]
        elif kind=="track":
            d["order"].remove(name)
            del d["tracks"][name]
        elif kind in ("section","marker"):
            del d[kind+"s"][name]
        else:
            raise ValueError("Choose note, clip, track, pattern, effect, automation, section or marker")

    @command
    def rename(self,kind,name,new,owner=None):
        """Rename a component and update placements, routes and automation references."""
        d=self.data
        if not isinstance(new,str) or not new.strip(): raise ValueError("Choose a nonempty name")
        if kind=="effect":
            chain=self._chain(owner)
            if any(f["id"]==new for f in chain): raise ValueError("Effect ID in use")
            fx=next((f for f in chain if f["id"]==name),None)
            if fx is None: raise ValueError("Unknown effect")
            fx["id"]=new
            if owner in d["tracks"]:
                auto=d["tracks"][owner]["automation"]
                for suffix in (".mix",".cutoff"):
                    if name+suffix in auto: auto[new+suffix]=auto.pop(name+suffix)
            return
        if kind=="clip": table=d["tracks"][owner]["clips"]
        elif kind in ("track","bus","pattern","section","marker","instrument","asset"):
            table=d["buses" if kind=="bus" else kind+"s"]
        else: raise ValueError("Choose track, bus, pattern, clip, section, marker, instrument, asset or effect")
        if name not in table or new in table: raise ValueError("Missing source or name already in use")
        if kind in ("track","bus"): self._new_mixer_name(new)
        if kind=="instrument" and new in PRESETS: raise ValueError("Choose a name outside the preset list")
        if kind=="track":
            d["order"][d["order"].index(name)]=new
            table[name].setdefault("seed_name",name)
        # Preserve insertion order for coincident notes and floating-point mix sums.
        entries=[(new if k==name else k,v) for k,v in table.items()]
        table.clear(); table.update(entries)
        for tr in d["tracks"].values():
            if kind=="bus":
                if tr["bus"]==name: tr["bus"]=new
                if name in tr["sends"]: tr["sends"][new]=tr["sends"].pop(name)
            if kind=="instrument" and tr["instrument"]==name: tr["instrument"]=new
            for clip in tr["clips"].values():
                if (kind,clip["type"]) in (("pattern","pattern"),("asset","audio")) and clip["source"]==name:
                    clip["source"]=new
                if kind=="instrument" and clip.get("instrument")==name: clip["instrument"]=new
        if kind=="instrument":
            for pat in d["patterns"].values():
                for note in pat["notes"]:
                    if note.get("instrument")==name: note["instrument"]=new
        if kind=="asset":
            for inst in d["instruments"].values():
                for zone in inst.get("zones",[]):
                    if zone["asset"]==name: zone["asset"]=new
