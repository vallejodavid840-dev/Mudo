import json, subprocess, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def ff(*args):
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


BASE = "testsrc2=s=640x360:r=24:d=4"
ENC = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast"]


@pytest.fixture(scope="session")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("vids")
    v = {}
    def mk(name, vf, src=BASE, extra=()):
        p = d / f"{name}.mp4"
        ff("-f", "lavfi", "-i", src, *( ["-vf", vf] if vf else []), *extra, *ENC, str(p))
        v[name] = p
    mk("clean", "")
    mk("flicker", "eq=brightness='if(eq(mod(n,2),0),0.18,-0.18)':eval=frame")
    mk("black", "", src="color=c=black:s=640x360:r=24:d=3")
    # congelado: 1.5 s de movimiento, luego imagen detenida 2.5 s
    mk("frozen", "select='lt(n,36)+gte(n,36)*eq(n,36)',tpad=stop_mode=clone:stop_duration=2.5")
    # corte de escena brusco a mitad del plano
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=24:d=2", "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=24", "-filter_complex",
       "[1:v]trim=duration=2,setpts=PTS-STARTPTS[b];[0:v][b]concat=n=2:v=1:a=0", *ENC, str(d / "cut.mp4"))
    v["cut"] = d / "cut.mp4"
    (d / "corrupt.mp4").write_bytes(b"not a video" * 200)
    v["corrupt"] = d / "corrupt.mp4"
    return v
