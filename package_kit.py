"""Build a self-contained chat kit from this checkout and verify its extracted contents."""
import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from example import demo

ROOT = Path(__file__).resolve().parent
EXAMPLES = ("lily-relay.gstudio", "lily-relay.wav", "lily-relay.mid", "session.png",
            "timing.json", "jumps-12fps.json", "inspection.json", "revision-summary.json",
            "revision.gstudio", "droplet.wav")

def package(output, rendered=None):
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        if rendered is None:
            rendered = temp / "render"
            demo(rendered)
        rendered = Path(rendered)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for src in sorted([*ROOT.glob("*.py"), ROOT/"README.md", ROOT/"AGENTS.md", ROOT/"RELEASE.md"]):
                archive.write(src, src.name)
            for name in EXAMPLES:
                archive.write(rendered/name, "examples/"+name)
        extracted = temp / "fresh"
        with zipfile.ZipFile(output) as archive:
            if archive.testzip() is not None:
                raise ValueError("Invalid kit CRC")
            archive.extractall(extracted)
        subprocess.run([sys.executable,"-S","-m","unittest","-q"], cwd=extracted, check=True)
        subprocess.run([sys.executable,"-S","cli.py","wav","examples/lily-relay.gstudio","verified.wav"],
                       cwd=extracted,check=True)
        if (extracted/"verified.wav").read_bytes() != (rendered/"lily-relay.wav").read_bytes():
            raise ValueError("Example WAV differs from fresh project render")
        changes=json.loads((extracted/"examples/revision-summary.json").read_text())
        if changes["changed_stems"] != ["Reeds"]:
            raise ValueError("Expected the Reeds stem alone to change")

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--rendered",help="Use output from example.py")
    args=parser.parse_args()
    package(args.output,args.rendered)
