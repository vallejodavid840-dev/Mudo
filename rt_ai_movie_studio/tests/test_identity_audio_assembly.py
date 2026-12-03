import subprocess
import cv2, numpy as np
import pytest
from conftest import ff, ENC
from rtstudio.qc import identity, audio
from rtstudio.qc.media import video_info
from rtstudio import assembly
from rtstudio.repair import plan_repair


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("m")
    img = np.full((360, 640, 3), (200, 120, 40), np.uint8); cv2.circle(img, (320, 180), 90, (30, 30, 220), -1)
    cv2.imwrite(str(d / "key.png"), img)
    other = np.full((360, 640, 3), (40, 200, 120), np.uint8); cv2.circle(other, (200, 100), 60, (250, 250, 20), -1)
    cv2.imwrite(str(d / "other.png"), other)
    for n in ("key", "other"):
        ff("-loop", "1", "-i", str(d / f"{n}.png"), "-t", "2", "-vf", "crop=w=iw*0.9:h=ih*0.9:x='(iw-ow)/2+sin(t*3)*20':y='(ih-oh)/2'", "-r", "24", *ENC, str(d / f"{n}.mp4"))
    ff("-f", "lavfi", "-i", "sine=f=300:d=2", str(d / "tone.wav"))
    ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "2", str(d / "silent.wav"))
    ff("-f", "lavfi", "-i", "sine=f=300:d=6", str(d / "long.wav"))
    ff("-f", "lavfi", "-i", "sine=f=300:d=2", "-af", "volume=30dB,alimiter=limit=1:level=disabled", str(d / "clip.wav"))
    return d


def test_identity_same_vs_changed(media):
    e = identity.Embedder()
    ok, _ = identity.check_identity(media / "key.mp4", 8, media / "key.png", [], e)
    assert not [x for x in ok if x.code == "identity_drift"]
    bad, _ = identity.check_identity(media / "other.mp4", 8, media / "key.png", [], e)
    assert any(x.code == "identity_drift" for x in bad)


def test_palette_mismatch(media):
    d, m = identity.check_identity(media / "other.mp4", 8, media / "other.png", [str(media / "key.png")], identity.Embedder())
    assert any(x.code == "palette_mismatch" for x in d)
    d, m = identity.check_identity(media / "key.mp4", 8, media / "key.png", [str(media / "key.png")], identity.Embedder())
    assert not any(x.code == "palette_mismatch" for x in d)


def test_continuity(media):
    e = identity.Embedder()
    assert identity.check_continuity(media / "key.mp4", media / "key.mp4", e) == []
    assert identity.check_continuity(media / "key.mp4", media / "other.mp4", e)[0].code == "continuity_break"


def test_audio_checks(media):
    codes = lambda f, kind="tts", dur=2.0, st=0.0: {d.code for d in audio.check_audio_file(media / f, kind, dur, st)[0]}
    assert codes("tone.wav") == set()
    assert "audio_silent" in codes("silent.wav")
    assert "dialogue_overruns_shot" in codes("long.wav")
    assert "dialogue_overruns_shot" in codes("tone.wav", st=1.0)
    assert "audio_clipping" in codes("clip.wav")


def test_assembly_transitions_and_music(media, tmp_path):
    w, h, fps = 320, 180, 24
    a = assembly.render_shot(media / "key.mp4", [{"path": media / "tone.wav", "start": 0.5}], tmp_path / "a.mp4", w, h, fps)
    b = assembly.render_shot(media / "other.mp4", [], tmp_path / "b.mp4", w, h, fps)
    c = assembly.render_shot(media / "key.mp4", [{"path": media / "long.wav", "start": 0}], tmp_path / "c.mp4", w, h, fps)
    assert video_info(c)["duration"] == pytest.approx(5.0, abs=0.2)   # el audio largo congela el último fotograma (máx. +3 s)
    seg = assembly.join_sequence([a, b, c], ["dissolve", "cut"], tmp_path / "seq.mp4", media / "long.wav")
    i = video_info(seg)
    assert i["has_audio"] and i["width"] == w
    assert i["duration"] == pytest.approx(2.5 + 2 - 0.5 + 5, abs=0.3)   # a se extiende a 2.5 s por su audio
    movie = assembly.concat_segments([seg, seg], tmp_path / "m.mp4")
    assert video_info(movie)["duration"] == pytest.approx(2 * i["duration"], abs=0.3)


def test_repair_escalation_and_routing():
    d = [{"code": "flicker", "severity": "major"}]
    p1, p2, p3 = (plan_repair(d, n)[0] for n in (1, 2, 3))
    assert not p1.regen_keyframe and p2.reduce_motion and p3.regen_keyframe and p3.shorten
    ids = plan_repair([{"code": "identity_drift", "severity": "major"}], 2)[0]
    assert ids.regen_keyframe and "different hairstyle" in ids.extra_negative
    assert [p.target for p in plan_repair([{"code": "audio_clipping", "severity": "major"}, {"code": "glitch", "severity": "major"}], 1)] == ["audio", "video"]
    assert plan_repair([{"code": "continuity_break", "severity": "minor"}], 1) == []    # menores no disparan regeneración


def test_single_shot_sequence_with_music(media, tmp_path):
    a = assembly.render_shot(media / "key.mp4", [], tmp_path / "a.mp4", 320, 180, 24)
    seg = assembly.join_sequence([a], [], tmp_path / "s.mp4", media / "long.wav")
    assert video_info(seg)["has_audio"] and video_info(seg)["duration"] == pytest.approx(2.0, abs=0.2)
