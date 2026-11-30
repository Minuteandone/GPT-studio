"""Standard MIDI File format 0/1, PPQ timing and General MIDI approximations."""
import math
import struct
from pathlib import Path
PPQ=960
GM={"piano":0,"electric":4,"bell":10,"marimba":12,"strings":48,"pad":89,"brass":61,"reed":71,"flute":73,
    "pluck":24,"lead":80,"bass":38,"organ":16,"chip":80,"air":99,"glass":98}
DRUM={"kick":36,"snare":38,"hat":42,"clap":39,"tom":45}
def vlq(n):
    if not 0<=n<=0xfffffff: raise ValueError("Invalid MIDI delta")
    b=[n&127]
    while n>127: n>>=7; b.append((n&127)|128)
    return bytes(reversed(b))
def meta(kind,data): return bytes([255,kind])+vlq(len(data))+data
def track_chunk(events):
    out=bytearray(); last=0
    for tick,priority,msg in sorted(events,key=lambda e:e[:2]):
        out+=vlq(tick-last)+msg; last=tick
    out+=b"\x00\xff\x2f\x00"
    return b"MTrk"+struct.pack(">I",len(out))+out
def write(p,path):
    d=p.data; conductor=[]
    for b,bpm in d["tempos"]: conductor.append((round(b*PPQ),0,meta(81,round(60_000_000/bpm).to_bytes(3,"big"))))
    for b,num,den in d["meters"]: conductor.append((round(b*PPQ),0,meta(88,bytes([num,int(math.log2(den)),24,8]))))
    for label,b in d["markers"].items(): conductor.append((round(b*PPQ),1,meta(6,label.encode())))
    for name,(a,b) in d["sections"].items(): conductor.append((round(a*PPQ),1,meta(6,name.encode())))
    chunks=[track_chunk(conductor)]; channels=[i for i in range(16) if i!=9]; used=0
    for name in d["order"]:
        tr=d["tracks"][name]; notes=p.events(name)
        if not notes: continue
        percussion=tr["kind"]=="drum"
        if not percussion and used==15: raise ValueError("MIDI export supports 15 pitched tracks per file")
        channel=9 if percussion else channels[used]
        if not percussion: used+=1
        events=[(0,-3,meta(3,name.encode())),(0,-2,bytes([192+channel,GM.get(tr["instrument"],0)])),
                (0,-2,bytes([176+channel,7,round(min(1,tr["volume"])*127)])),
                (0,-2,bytes([176+channel,10,round((tr["pan"]+1)*63.5)]))]
        programs=set()
        for e in notes:
            key=DRUM.get(e["instrument"],round(e["pitch"])) if percussion else round(e["pitch"])
            if not 0<=key<=127: raise ValueError("MIDI pitch outside 0..127")
            a=round(PPQ*e["at"]); b=max(a+1,round(PPQ*(e["at"]+e["duration"])))
            program=GM.get(e["instrument"],GM.get(tr["instrument"],0))
            if not percussion and (a,program) not in programs:
                events.append((a,1,bytes([192+channel,program])))
                programs.add((a,program))
            if e["velocity"]==0: continue
            events.extend([(a,2,bytes([144+channel,key,max(1,round(e["velocity"]*127))])),
                           (b,0,bytes([128+channel,key,0]))])
        for param,cc in (("volume",7),("pan",10)):
            for beat,value in tr["automation"].get(param,[]):
                value=min(1,value) if param=="volume" else (value+1)/2
                events.append((round(beat*PPQ),1,bytes([176+channel,cc,round(127*value)])))
        chunks.append(track_chunk(events))
    Path(path).write_bytes(b"MThd"+struct.pack(">IHHH",6,1,len(chunks),PPQ)+b"".join(chunks))

def read(path):
    from studio import Project
    raw=Path(path).read_bytes()
    if len(raw)>8_000_000 or raw[:4]!=b"MThd": raise ValueError("Expected SMF under 8 MB")
    size,fmt,tracks,ppq=struct.unpack_from(">IHHH",raw,4)
    if fmt not in (0,1) or not 0<ppq<32768 or size<6: raise ValueError("Only PPQ MIDI formats 0 and 1 are supported")
    pos=8+size; p=Project(); programs={}; names=set(); seq=0
    with p.transaction():
        for ti in range(tracks):
            if raw[pos:pos+4]!=b"MTrk": raise ValueError("Missing MIDI track")
            end=pos+8+int.from_bytes(raw[pos+4:pos+8],"big"); pos+=8
            if end>len(raw): raise ValueError("Truncated MIDI")
            tick=0; status=None; title=f"Track {ti+1}"; pending={}; channels={}
            def byte():
                nonlocal pos
                if pos>=end: raise ValueError("Truncated MIDI event")
                v=raw[pos]; pos+=1; return v
            def number():
                n=0
                for _ in range(4):
                    v=byte(); n=n*128+(v&127)
                    if v<128: return n
                raise ValueError("Invalid MIDI variable integer")
            while pos<end:
                tick+=number(); beat=tick/ppq
                if pos>=end: raise ValueError("Missing MIDI event")
                if raw[pos]>=128: status=byte()
                if status is None: raise ValueError("Invalid running status")
                if status in (255,240,247):
                    typ=byte() if status==255 else None; length=number()
                    if pos+length>end: raise ValueError("Truncated MIDI payload")
                    data=raw[pos:pos+length]; pos+=length; status=None
                    if typ==3: title=data.decode(errors="replace") or title
                    elif typ==81: p.tempo(beat,60_000_000/int.from_bytes(data,"big"))
                    elif typ==88: p.meter(beat,data[0],2**data[1])
                    elif typ==6: p.marker(data.decode(errors="replace"),beat)
                    continue
                hi,ch=status>>4,status&15
                if hi not in range(8,15): raise ValueError("Unsupported MIDI status")
                a=byte(); b=None if hi in (12,13) else byte()
                if hi==11 and a in (7,10) and ch in channels:
                    tr=p.data["tracks"][channels[ch][0]]
                    key="volume" if a==7 else "pan"
                    val=b/127 if a==7 else b/63.5-1
                    pts=tr["automation"].setdefault(key,[])
                    pts[:]=[x for x in pts if x[0]!=beat]+[[beat,val]]
                if hi==12: programs[ch]=next((k for k,v in GM.items() if v==a),"piano")
                if hi==9 and b:
                    if ch not in channels:
                        name=title
                        while name in names: seq+=1; name=f"{title} {seq}"
                        names.add(name); pattern="MIDI "+name; channels[ch]=(name,pattern)
                        p.track(name,programs.get(ch,"piano"),"drum" if ch==9 else "instrument")
                        p.pattern(pattern); p.place(name,pattern)
                    pending.setdefault((ch,a),[]).append((beat,b,programs.get(ch,"piano")))
                elif hi==8 or (hi==9 and b==0):
                    queue=pending.get((ch,a),[])
                    if not queue: continue
                    at,vel,inst=queue.pop(0); name,pattern=channels[ch]
                    p.note(pattern,a,at,max(1/ppq,beat-at),vel/127,instrument=next((k for k,v in DRUM.items() if v==a),"hat") if ch==9 else inst)
                    p.data["patterns"][pattern]["length"]=max(beat,p.data["patterns"][pattern]["length"])
    return p
