"""Measure deterministic cold and warm mixdown on this machine."""
import argparse
import json
import tempfile
import time
from example import compose
def run(rate):
    with tempfile.TemporaryDirectory() as d:
        p=compose(d); a=p.render(rate=rate); cold=dict(p.last_render); b=p.render(rate=rate)
        assert a==b
        return dict(duration=len(a)/(rate*2),tracks=len(p.data["tracks"]),notes=len(p.events()),cold=cold,warm=p.last_render)
if __name__=="__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("--rate",type=int,default=11025)
    print(json.dumps(run(parser.parse_args().rate),indent=2))
