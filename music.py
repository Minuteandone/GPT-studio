"""Musical coordinates. Beat means a quarter note. C4 is MIDI 60."""
import bisect
import math
import re

SCALES={"major":[0,2,4,5,7,9,11],"minor":[0,2,3,5,7,8,10],"dorian":[0,2,3,5,7,9,10],"pentatonic":[0,2,4,7,9],"blues":[0,3,5,6,7,10]}
CHORDS={"major":[0,4,7],"minor":[0,3,7],"dim":[0,3,6],"aug":[0,4,8],"sus2":[0,2,7],"sus4":[0,5,7],"7":[0,4,7,10],"maj7":[0,4,7,11],"m7":[0,3,7,10]}
def pitch(value,tuning=440):
    if isinstance(value,str):
        if value.lower().endswith("hz"):
            value=69+12*math.log2(float(value[:-2])/tuning)
        else:
            m=re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)",value)
            if not m: raise ValueError("Use a pitch such as C4, Bb3, 60 or 440Hz")
            name,acc,octave=m.groups()
            value=12*(int(octave)+1)+dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)[name.upper()]+{"":0,"#":1,"b":-1}[acc]
    if not 0<=value<=127: raise ValueError("Pitch outside MIDI 0..127")
    return float(value)

def hz(note,tuning=440): return tuning*2**((note-69)/12)
def note_name(p):
    n=round(p)
    return ("C C# D D# E F F# G G# A A# B".split()[n%12]+str(n//12-1))
def interval(root,semitones): return pitch(root)+semitones
def chord(root,kind="major"): return [interval(root,x) for x in CHORDS[kind]]
def scale(root,kind="major"): return [interval(root,x) for x in SCALES[kind]]
def arpeggio(notes,octaves=1): return [pitch(n)+12*i for i in range(octaves) for n in notes]

def seconds(tempos,beat):
    total=0.
    for i,(start,bpm) in enumerate(tempos):
        if beat<=start: break
        stop=min(beat,tempos[i+1][0]) if i+1<len(tempos) else beat
        total+=(stop-start)*60/bpm
    return total

def beat_at(tempos,t):
    for i,(beat,bpm) in enumerate(tempos):
        span=(tempos[i+1][0]-beat)*60/bpm if i+1<len(tempos) else math.inf
        if t<=span: return beat+t*bpm/60
        t-=span

def curve(points,x,default):
    if not points: return default
    i=bisect.bisect_right(points,[x,math.inf])
    if i==0: return points[0][1]
    a,u=points[i-1]
    if i==len(points): return u
    b,v=points[i]
    return u+(v-u)*(x-a)/(b-a)
