"""Compact, dependency-free RGB PNG charts for a chat sandbox."""
import math
import struct
import zlib
from pathlib import Path
from music import note_name,curve
from inspect_audio import spectrum
from dsp import envelope
FONT=dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,!?:-+/%",
 "25755 65656 34443 65556 74647 74644 34553 55755 72227 11152 55655 44447 57755 57775 25552 65644 25573 65655 34216 72222 55557 55552 55775 55255 55222 71247 75557 26227 71247 71217 55711 74617 74657 71111 75757 75717 00000 00002 00024 22202 71202 02020 00700 02720 11244 51245".split()))
BG=(16,25,38); GRID=(45,61,76); WHITE=(227,234,226)
COLORS=[(106,217,187),(251,190,109),(163,168,250),(237,134,153),(125,195,230)]
KINDS=("roll","arrangement","waveform","spectrogram","spectrum","envelope","automation","mixer","stereo","drums")
class Chart:
    def __init__(self,w,h):
        if not 100<=w<=2400 or not 80<=h<=2400: raise ValueError("Chart dimensions outside 100..2400 x 80..2400")
        self.w,self.h=w,h; self.p=bytearray(bytes(BG)*(w*h))
    def rect(self,x,y,u,v,color):
        l,r=max(0,int(x)),min(self.w,int(u)); t,b=max(0,int(y)),min(self.h,int(v))
        if r<=l: return
        line=bytes(color)*(r-l)
        for j in range(t,b): self.p[3*(j*self.w+l):3*(j*self.w+r)]=line
    def label(self,x,y,s,color=WHITE,scale=1):
        for ch in str(s).upper():
            for j,row in enumerate(FONT.get(ch,FONT["?"])):
                for i in range(3):
                    if int(row)&(4>>i): self.rect(x+i*scale,y+j*scale,x+(i+1)*scale,y+(j+1)*scale,color)
            x+=4*scale
    def png(self,path):
        def chunk(k,d): return struct.pack(">I",len(d))+k+d+struct.pack(">I",zlib.crc32(k+d))
        raw=b"".join(b"\0"+self.p[i:i+3*self.w] for i in range(0,len(self.p),3*self.w))
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",self.w,self.h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b""))

def draw(p,kind,track,start,end,w,h,rate,parameter,legend=True):
    if kind not in KINDS: raise ValueError("Choose "+", ".join(KINDS))
    c=Chart(w,h); left,top,right,bottom=56,36,w-12,h-27
    font=2 if w>=360 and h>=150 else 1
    if font==2: left=min(124,max(76,w//5))
    W,H=right-left,bottom-top
    c.label(10,9,kind+" / "+(track or p.data["title"]),scale=2)
    names=[track] if track else p.data["order"]; notes=p.events(track)
    end=max(start+.01,p.end()) if end is None else end
    if not 0<=start<end: raise ValueError("Invalid chart beat range")
    def x(b): return left+(b-start)/(end-start)*W
    def axis(a,b,unit):
        for i in range(5):
            at=left+W*i/4; c.rect(at,top,at+1,bottom,GRID); value=f"{a+(b-a)*i/4:.1f}"; c.label(min(at,w-4*font*len(value)),bottom+4,value,scale=font)
        c.label(4,bottom+4,unit,scale=font)
    def row(j,total,label):
        y=top+H*j/total; size=font if H/total>=12 else 1; c.label(2,y+2,label[:(left-4)//(4*size)],scale=size); c.rect(left,y,right,y+1,GRID)
        return y
    if kind=="roll":
        axis(start,end,"BEAT"); visible=[e for e in notes if e["at"]<end and e["at"]+e["duration"]>start]
        low=min([round(e["pitch"]) for e in visible] or [60])-1; high=max([round(e["pitch"]) for e in visible] or [72])+1
        height=H/(high-low+1)
        last_label=bottom+20
        for k in range(low,high+1):
            y=top+(high-k)*height
            if k%12 in (1,3,6,8,10): c.rect(left-10,y,left-1,y+height,(83,96,110))
            if k%12==0 or height>=6: c.rect(left,y,right,y+1,GRID)
            if k%12==0 or (height>=6*font and last_label-y>=6*font):
                c.label(4,min(y,bottom-5*font),note_name(k),scale=font)
                last_label=y
        for e in visible:
            y=top+(high-e["pitch"])*height
            c.rect(max(left,x(e["at"])),y,min(right,x(e["at"]+e["duration"])),y+max(2,height*.8),COLORS[names.index(e["track"])%5])
    elif kind in ("arrangement","drums"):
        axis(start,end,"BEAT")
        rows=names if kind=="arrangement" else sorted({e["instrument"] for e in notes if p.data["tracks"][e["track"]]["kind"]=="drum"})
        for j,name in enumerate(rows):
            y=row(j,len(rows),name); height=max(2,H/len(rows)-3)
            if kind=="drums":
                for e in notes:
                    if e["instrument"]==name and start<=e["at"]<end: c.rect(x(e["at"]),y+1,min(right,x(e["at"]+.16)),y+height,COLORS[j%5])
            else:
                for clip_id,clip in p.data["tracks"][name]["clips"].items():
                    a=clip["at"]
                    if clip["type"]=="pattern":
                        length=p.data["patterns"][clip["source"]]["length"]*clip["stretch"]
                        def edge(i): return a+i*length
                    else:
                        asset=p.data["assets"][clip["source"]]; ed=clip["edits"]
                        length=(ed.get("end",asset["frames"]/asset["rate"])-ed.get("start",0))*clip["stretch"]*ed.get("loop",1)
                        def edge(i): return p.beat(p.time(a)+length*i)
                    for i in range(clip["repeat"]):
                        l=max(left,x(edge(i))); r=min(right,x(edge(i+1))-1)
                        shade=COLORS[j%5]
                        if i%2: shade=tuple(int(v*.82) for v in shade)
                        c.rect(l,y+2,r,y+height,shade)
                        size=font if height>=15 else 1
                        capacity=max(0,int((r-l-5)/(4*size)))
                        label=clip["source"] if clip_id.startswith("c") and clip_id[1:].isdigit() else clip_id
                        if clip["repeat"]>1: label=f"{i+1} "+label
                        if height>=8 and capacity:
                            c.label(l+3,y+3,label[:capacity],color=BG,scale=size)
    elif kind in ("waveform","spectrum","spectrogram"):
        buf=p.render(rate=rate,tracks=names,start=start,end=end); frames=len(buf)//2
        if kind=="spectrum":
            axis(0,rate/2,"HZ")
            vals=spectrum(buf,rate,max(0,frames//2-256))
            for f,v in vals:
                pos=left+W*f/(rate/2); level=max(0,min(1,(20*math.log10(max(1e-6,v))+72)/72))
                c.rect(pos,bottom-H*level,pos+max(1,W/256),bottom,COLORS[0])
            c.label(5,top,"0 DB"); c.label(5,bottom-7,"-72 DB")
        elif kind=="waveform":
            axis(p.time(start),p.time(end),"SEC"); c.label(4,top,"+1"); c.label(4,bottom-6,"-1")
            for i in range(W):
                a=frames*i//W; b=max(a+1,frames*(i+1)//W)
                vals=buf[2*a:2*b]
                if vals: c.rect(left+i,top+H*(1-min(1,max(vals)))/2,left+i+1,top+H*(1-max(-1,min(vals)))/2+1,COLORS[0])
        else:
            axis(p.time(start),p.time(end),"SEC"); c.label(2,top,f"{rate//2} HZ"); c.label(2,bottom-5,"0 HZ")
            if legend:
                sw=min(90,W//3)
                for k in range(sw):
                    level=k/max(1,sw-1)
                    c.rect(left+k,22,left+k+1,28,(int(18+232*level),int(31+144*level),int(49+54*level)))
                c.label(left+sw+4,22,"-65 TO 0 DB")
            cols=min(120,W)
            for i in range(cols):
                vals=spectrum(buf,rate,i*frames//cols,256)
                for j,(_,v) in enumerate(vals):
                    a=min(1,max(0,(20*math.log10(max(1e-6,v))+65)/65))
                    c.rect(left+i*W/cols,bottom-(j+1)*H/128,left+(i+1)*W/cols,bottom-j*H/128,(int(18+232*a),int(31+144*a),int(49+54*a)))
    elif kind in ("mixer","stereo"):
        axis(0,1,"LEVEL")
        for j,name in enumerate(names):
            y=row(j,len(names),name); buf=p.render(tracks=[name],rate=rate,start=start,end=end)
            for ch in (0,1):
                level=max(map(abs,buf[ch::2]),default=0) if kind=="mixer" else math.sqrt(sum(v*v for v in buf[ch::2])/max(1,len(buf)//2))
                c.rect(left,y+2+ch*5,left+W*min(1,level),y+6+ch*5,COLORS[ch])
        c.label(left,23,"LEFT TEAL / RIGHT AMBER")
    else:
        tr=p.data["tracks"][track or names[0]]
        if kind=="envelope":
            adsr=p.patch(tr["instrument"])["adsr"]; sustain=adsr[0]+adsr[1]+.4; dur=sustain+adsr[3]
            vals=[envelope(i*dur/W,sustain,adsr) for i in range(W)]; axis(0,dur,"SEC")
        else:
            pts=tr["automation"].get(parameter,[])
            vals=[curve(pts,start+i*(end-start)/W,tr.get(parameter,0)) for i in range(W)]
            axis(start,end,"BEAT"); c.label(left,23,parameter)
        lo=min(0,min(vals)); hi=max(lo+.01,max(vals)); c.label(2,top,round(hi,2)); c.label(2,bottom-5,round(lo,2))
        last=bottom
        for i,val in enumerate(vals):
            y=bottom-H*(val-lo)/(hi-lo); c.rect(left+i,min(y,last),left+i+1,max(y,last)+2,COLORS[1]); last=y
    return c

def preview(p,path,kind="roll",track=None,start=0,end=None,width=640,height=220,rate=8000,parameter="volume",legend=True):
    if kind=="contact":
        views=["arrangement","roll","drums","waveform","spectrogram","mixer"]
        out=Chart(width*2,height*3)
        for idx,v in enumerate(views):
            tile=draw(p,v,track,start,end,width,height,rate,parameter,legend)
            for y in range(height):
                dest=3*((idx//2*height+y)*out.w+idx%2*width); out.p[dest:dest+3*width]=tile.p[y*width*3:(y+1)*width*3]
    else: out=draw(p,kind,track,start,end,width,height,rate,parameter,legend)
    out.png(path)
