"""Measurements use floating-point pre-export samples. Musical labels are estimates."""
import cmath
import math
from collections import Counter
from audio import silence
from music import note_name,SCALES

def fft(values):
    n=len(values)
    if n==1: return values
    a=fft(values[::2]); b=fft(values[1::2]); half=n//2
    part=[cmath.exp(-2j*math.pi*k/n)*b[k] for k in range(half)]
    return [x+y for x,y in zip(a,part)]+[x-y for x,y in zip(a,part)]

def spectrum(buf,sr,offset=0,n=512):
    if n<8 or n>8192 or n&(n-1): raise ValueError("FFT size must be a power of two from 8 to 8192")
    mono=[(buf[2*i]+buf[2*i+1])*.5 if 0<=2*i+1<len(buf) else 0 for i in range(offset,offset+n)]
    data=fft([x*(.5-.5*math.cos(2*math.pi*i/(n-1))) for i,x in enumerate(mono)])
    return [(i*sr/n,abs(v)*4/n) for i,v in enumerate(data[:n//2])]

def db(x): return 20*math.log10(max(1e-9,x))
def measure(buf,sr):
    frames=len(buf)//2
    peak=max(map(abs,buf),default=0)
    sq=[sum(v*v for v in buf[c::2])/max(1,frames) for c in range(2)]
    rms=math.sqrt(sum(sq)/2)
    bands=[0.]*5; peaks=Counter()
    for k in range(min(12,max(1,frames//512))):
        spec=spectrum(buf,sr,round(k*max(0,frames-512)/max(1,min(11,frames//512-1))))
        for hz,v in spec:
            bands[sum(hz>=limit for limit in (120,500,2000,6000))]+=v*v
        for f,v in spec[1:]: peaks[f]+=v*v
    # Autocorrelation over the loudest short analysis window is intended for monophonic material.
    windows=[i for i in range(0,frames,max(1,frames//32))] or [0]
    offset=max(windows,key=lambda i:sum(v*v for v in buf[2*i:2*(i+512)]))
    mono=[(buf[2*i]+buf[2*i+1])/2 for i in range(offset,min(frames,offset+2048),max(1,sr//11025))]
    ar=sr/max(1,sr//11025); lags=range(max(2,int(ar/1500)),min(len(mono)//2,int(ar/45)))
    scores=[]
    for lag in lags:
        a=mono[:-lag]; b=mono[lag:]
        scores.append(sum(x*y for x,y in zip(a,b))/max(1e-15,math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))))
    candidates=[i for i in range(1,len(scores)-1) if scores[i]>=scores[i-1] and scores[i]>scores[i+1] and scores[i]>.7]
    f0=ar/lags[next((i for i in candidates if scores[i]>=max(scores)*.95),candidates[0])] if candidates else None
    windows_rms=[math.sqrt(sum(x*x for x in buf[i:i+max(2,sr//5)])/max(1,len(buf[i:i+max(2,sr//5)]))) for i in range(0,len(buf),max(2,sr//5))]
    levels=sorted(db(v) for v in windows_rms if v>.0001)
    dynamic=levels[int(.95*(len(levels)-1))]-levels[int(.05*(len(levels)-1))] if levels else 0
    harmonics=[]
    if f0 is not None:
        bins=spectrum(buf,sr,offset,1024)
        for h in range(1,7):
            j=round(h*f0*1024/sr)
            if j<len(bins): harmonics.append({"multiple":h,"estimated_hz":h*f0,"amplitude":max(v for f,v in bins[max(0,j-1):j+2])})
    return dict(measured=dict(duration_seconds=frames/sr,peak=peak,rms=rms,rms_dbfs=db(rms),peak_dbfs=db(peak),
        crest_db=db(peak)-db(rms),window_dynamic_range_db=dynamic,clipped_frames=sum(max(abs(buf[i]),abs(buf[i+1]))>1 for i in range(0,len(buf),2)),
        channel_rms=[math.sqrt(v) for v in sq],dc_offset=[sum(buf[c::2])/max(1,frames) for c in (0,1)],
        silence_seconds=silence(buf,sr)),estimated=dict(fundamental_hz=f0,harmonics=harmonics,loudness_proxy_dbfs=db(rms),
        band_energy_fractions=[v/max(1e-15,sum(bands)) for v in bands],band_edges_hz=[120,500,2000,6000],
        strongest_fft_bins_hz=[f for f,v in peaks.most_common(6) if v>1e-10]))

def report(p,track=None,rate=8000):
    notes=p.events(track); edges=[]; hist=Counter()
    for e in notes:
        edges.extend([(e["at"],1),(e["at"]+e["duration"],-1)]); hist[round(e["pitch"])%12]+=1
    active=poly=0
    for _,delta in sorted(edges): active+=delta; poly=max(poly,active)
    keys=sorted(((sum(hist[(root+i)%12] for i in SCALES[mode]),note_name(60+root)[:-1]+" "+mode)
                for mode in ("major","minor") for root in range(12)),reverse=True)
    buf=p.render(tracks=[track] if track else None,rate=rate)
    simultaneous=[]; chord_shapes={"major":{0,4,7},"minor":{0,3,7},"dim":{0,3,6},"7":{0,4,7,10},"m7":{0,3,7,10}}
    sounding={}; changes={}
    for i,e in enumerate(notes):
        changes.setdefault(e["at"],[]).append((i,e["pitch"]))
        changes.setdefault(e["at"]+e["duration"],[]).append((i,None))
    for b,items in sorted(changes.items()):
        for i,v in items:
            if v is None: sounding.pop(i,None)
            else: sounding[i]=v
        if len(sounding)>1:
            pcs={round(v)%12 for v in sounding.values()}
            labels=[note_name(60+root)[:-1]+" "+name for root in sorted(pcs) for name,shape in chord_shapes.items()
                    if {(v-root)%12 for v in pcs}==shape]
            simultaneous.append(dict(beat=b,pitches=sorted(sounding.values()),possible_chords=labels))
    return dict(notes=notes,simultaneous=simultaneous,polyphony=poly,notes_per_beat=len(notes)/max(.001,p.end()),
                metadata=p.data["metadata"],tracks={k:{x:v for x,v in tr.items() if x!="clips"} for k,tr in p.data["tracks"].items()},
                estimated_keys=[k for n,k in keys[:3]] if hist else [],audio=measure(buf,rate),performance=p.last_render)

def compare(a,b,rate=8000,merge_gap=.05,exact=True):
    """Group nearby differences for reading. Exact intervals retain the 1e-7 threshold."""
    if not math.isfinite(merge_gap) or merge_gap<0: raise ValueError("merge_gap must be nonnegative seconds")
    def notes(p): return {(n["track"],n["clip"],n["iteration"],n["id"]):n for n in p.events()}
    x,y=notes(a),notes(b)
    changes=[dict(before=x.get(k),after=y.get(k)) for k in sorted(x.keys()|y.keys()) if x.get(k)!=y.get(k)]
    tracks=[]
    for name in sorted(a.data["tracks"].keys()|b.data["tracks"].keys()):
        if name not in a.data["tracks"] or name not in b.data["tracks"]: tracks.append(name); continue
        u=a.render(tracks=[name],rate=rate); v=b.render(tracks=[name],rate=rate)
        m=min(len(u),len(v))
        if u[:m]!=v[:m] or any(u[m:]) or any(v[m:]): tracks.append(name)
    u=a.render(rate=rate); v=b.render(rate=rate); regions=[]; start=None
    for i in range(max(len(u),len(v))//2+1):
        diff=any(abs((u[2*i+c] if 2*i+c<len(u) else 0)-(v[2*i+c] if 2*i+c<len(v) else 0))>1e-7 for c in (0,1))
        if diff and start is None: start=i
        if not diff and start is not None: regions.append([start/rate,i/rate]); start=None
    groups=[]
    for begin,stop in regions:
        if groups and begin-groups[-1][1]<=merge_gap:
            groups[-1][1]=stop
        else:
            groups.append([begin,stop])
    result=dict(note_changes=changes,changed_stems=tracks,grouped_seconds=groups,
                merge_gap_seconds=merge_gap,exact_interval_count=len(regions),before=measure(u,rate),after=measure(v,rate))
    if exact: result["changed_seconds"]=regions
    return result
