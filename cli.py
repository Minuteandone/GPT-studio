"""Offline GPT Studio command line."""
import argparse
import inspect
import json
from pathlib import Path
from studio import Project,COMMANDS,__version__
from midi_io import read
from inspect_audio import compare

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version",action="version",version="GPT Studio "+__version__)
    subs=cli.add_subparsers(dest="action",required=True)
    subs.add_parser("commands")
    for name in ("recipe","wav","midi","import-midi","inspect","preview","timing","stems","compare"):
        cmd=subs.add_parser(name); cmd.add_argument("input"); cmd.add_argument("output")
        if name=="compare":
            cmd.add_argument("--other",required=True)
            cmd.add_argument("--merge-gap",type=float,default=.05)
            cmd.add_argument("--summary-only",action="store_true")
        if name in ("inspect","wav","preview","stems"): cmd.add_argument("--rate",type=int,default=None)
        if name in ("wav","preview","inspect"): cmd.add_argument("--track")
        if name in ("wav","preview"):
            cmd.add_argument("--start",type=float,default=0); cmd.add_argument("--end",type=float)
        if name=="preview":
            cmd.add_argument("--kind",default="roll")
            cmd.add_argument("--no-legend",action="store_true")
        if name in ("wav","stems"): cmd.add_argument("--dry",action="store_true")
    a=cli.parse_args()
    if a.action=="commands":
        print(json.dumps({k:dict(arguments=str(inspect.signature(f)),help=f.__doc__ or "") for k,f in COMMANDS.items()},indent=2)); return
    if a.action=="recipe":
        r=json.loads(Path(a.input).read_text()); p=Project.load(r["open"]) if "open" in r else Project(**r.get("project",{}))
        p.batch(r["commands"]); p.save(a.output); return
    if a.action=="import-midi": read(a.input).save(a.output); return
    p=Project.load(a.input)
    if a.action=="wav": p.wav(a.output,rate=a.rate,tracks=a.track,start=a.start,end=a.end,dry=a.dry)
    elif a.action=="midi": p.midi(a.output)
    elif a.action=="preview": p.preview(a.output,a.kind,rate=a.rate or 8000,track=a.track,start=a.start,end=a.end,legend=not a.no_legend)
    elif a.action=="stems": p.stems(a.output,rate=a.rate,dry=a.dry)
    else:
        report=p.inspect(track=a.track,rate=a.rate or 8000) if a.action=="inspect" else p.timing() if a.action=="timing" else compare(p,Project.load(a.other),merge_gap=a.merge_gap,exact=not a.summary_only)
        Path(a.output).write_text(json.dumps(report,indent=2))
if __name__=="__main__": main()
