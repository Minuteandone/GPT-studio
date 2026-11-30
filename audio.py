"""Stereo float buffers, PCM interchange and granular sample edits."""
from array import array
import math
import sys
import wave
from pathlib import Path

def zeros(n): return array("f",[0])*n

def read_wav(path):
    with wave.open(str(path),"rb") as f:
        sr,w,ch=f.getframerate(),f.getsampwidth(),f.getnchannels()
        if f.getnframes()*ch*w>64_000_000 or ch not in (1,2) or w not in (1,2,3,4):
            raise ValueError("Expected a mono or stereo PCM WAV under 64 MB")
        raw=f.readframes(f.getnframes())
    if len(raw)%(ch*w): raise ValueError("Truncated PCM frame")
    out=array("f")
    for i in range(0,len(raw),w):
        v=(raw[i]-128)/128 if w==1 else int.from_bytes(raw[i:i+w],"little",signed=True)/(1<<(8*w-1))
        out.append(v)
        if ch==1: out.append(v)
    return sr,out

def wav(path,sr,buf,mono=False):
    values=((buf[i]+buf[i+1])*.5 for i in range(0,len(buf),2)) if mono else buf
    pcm=array("h",(round(max(-1,min(1,v))*32767) for v in values))
    if sys.byteorder!="little": pcm.byteswap()
    with wave.open(str(path),"wb") as f:
        f.setparams((1 if mono else 2,2,sr,0,"NONE","PCM"))
        f.writeframes(pcm.tobytes())

def interp(buf,x,ch):
    n=len(buf)//2
    if x<0 or x>=n: return 0.
    i=int(x); t=x-i
    return buf[2*i+ch]*(1-t)+buf[2*min(i+1,n-1)+ch]*t

def silence(buf,sr,threshold=.001,minimum=.04):
    runs=[]; start=None
    for i in range(len(buf)//2+1):
        quiet=2*i<len(buf) and max(abs(buf[2*i]),abs(buf[2*i+1]))<=threshold
        if quiet and start is None: start=i
        if not quiet and start is not None:
            if i-start>=sr*minimum: runs.append([start/sr,i/sr])
            start=None
    return runs

def edit(buf,sr,rate,start=0,end=None,reverse=False,stretch=1,semitones=0,fade_in=0,
         fade_out=0,normalize=False,channel="stereo",remove_silence=False,loop=1):
    end=len(buf)/(2*sr) if end is None else end
    if not 0<=start<end<=len(buf)/(2*sr)+1e-9 or not .05<=stretch<=20 or not -48<=semitones<=48:
        raise ValueError("Invalid trim, stretch or pitch")
    if channel not in ("mono","left","right","stereo") or not isinstance(loop,int) or loop<1:
        raise ValueError("Invalid channel or loop count")
    src=buf[2*round(start*sr):2*round(end*sr)]
    if remove_silence:
        cut=array("f"); last=0
        for a,b in silence(src,sr):
            cut.extend(src[last:2*round(a*sr)]); last=2*round(b*sr)
        cut.extend(src[last:]); src=cut
    n=len(src)//2
    if not n: return array("f")
    frames=round(n*rate/sr*stretch)
    if frames*loop>min(rate*300,8_000_000): raise ValueError("Clip exceeds render budget")
    out=zeros(2*frames)
    grain=max(8,round(rate*.04)); hop=grain//2
    pitch=2**(semitones/12)
    for i in range(frames):
        base=i*sr/rate/stretch
        for ch in range(2):
            source_ch=(0 if channel=="left" else 1 if channel=="right" else ch)
            def at(x): return interp(src,n-1-x if reverse else x,source_ch)
            if semitones==0 and stretch==1: v=at(base)
            else:
                k=i%hop; t=k/hop
                slope=sr/rate*(pitch-1/stretch)
                v=t*at(base+k*slope)+(1-t)*at(base+(k+hop)*slope)
            out[2*i+ch]=v
        if channel=="mono": out[2*i]=out[2*i+1]=(out[2*i]+out[2*i+1])/2
    gain=1/max(1e-12,max(map(abs,out),default=1)) if normalize else 1
    for i in range(frames):
        level=gain*min(1,i/max(1,fade_in*rate) if fade_in else 1,
                         (frames-1-i)/max(1,fade_out*rate) if fade_out else 1)
        out[2*i]*=level; out[2*i+1]*=level
    return out*loop
