from rtstudio.config import Settings
from rtstudio.qc import QCRunner


def run(vids, name, dur=4.0):
    s = Settings(); 
    r = QCRunner(s, None).inspect_shot(vids[name], {"duration": dur, "action": "x"}, None, [], [])
    return r, {d.code for d in r.defects}


def test_clean_video_is_approved(vids):
    r, codes = run(vids, "clean")
    assert r.approved, r.to_dict()
    assert r.levels["A"] == "pass" and r.levels["B"] == "pass" and r.levels["C"] == "pass"
    # honestidad: lo no verificado se declara
    assert r.levels["F"].startswith("skipped") and "NO verificados" in r.metrics["vlm"]


def test_flicker_detected(vids):
    r, codes = run(vids, "flicker")
    assert "flicker" in codes and not r.approved


def test_black_detected(vids):
    r, codes = run(vids, "black", 3.0)
    assert "black_frames" in codes and not r.approved


def test_frozen_detected(vids):
    r, codes = run(vids, "frozen", 4.0)
    assert "frozen_frames" in codes and not r.approved


def test_scene_cut_detected(vids):
    r, codes = run(vids, "cut")
    assert "unintended_cut" in codes and not r.approved


def test_corrupt_file_is_critical(vids):
    r, codes = run(vids, "corrupt")
    assert codes & {"unreadable", "file_missing", "no_video_stream"} and not r.approved


def test_duration_mismatch(vids):
    r, codes = run(vids, "clean", 9.0)
    assert "duration_mismatch" in codes
