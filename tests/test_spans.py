"""Which moments of an episode become crowd training audio and which become dialogue training audio."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from laughlab.spans import build_tracks

SR = 8000


def scene(level=0.056):
    """Nine seconds: talking alone, then a laugh alone, then both at once. Stems are exact."""
    rng = np.random.default_rng(0)
    t = np.arange(9 * SR) / SR
    talk = rng.normal(0, level, (len(t), 2)) * ((t < 3) | (t >= 6))[:, None]
    laugh = rng.normal(0, level, (len(t), 2)) * (t >= 3)[:, None]
    crowd_track, other_track, _ = build_tracks(talk + laugh, laugh, talk, SR)
    return talk + laugh, crowd_track, other_track


def part(x, start_s, end_s):
    return x[int(start_s * SR) : int(end_s * SR)]


def test_a_laugh_alone_becomes_crowd_audio():
    mix, crowd_track, other_track = scene()
    assert np.allclose(part(crowd_track, 3.5, 5.5), part(mix, 3.5, 5.5), atol=1e-6), "the laugh is kept as crowd"
    assert not part(other_track, 3.5, 5.5).any(), "the laugh is not dialogue"


def test_a_quietly_mixed_episode_keeps_its_laughs():
    mix, crowd_track, _ = scene(level=0.0056)  # 20 dB down
    assert np.allclose(part(crowd_track, 3.5, 5.5), part(mix, 3.5, 5.5), atol=1e-7), "a quiet laugh is still a laugh"


def test_talking_alone_becomes_dialogue_audio():
    mix, crowd_track, other_track = scene()
    assert np.allclose(part(other_track, 0.5, 2.5), part(mix, 0.5, 2.5), atol=1e-6), "the talking is kept as dialogue"
    assert not part(crowd_track, 0.5, 2.5).any(), "the talking is not crowd"


def test_a_laugh_over_talking_is_left_out():
    _, crowd_track, other_track = scene()
    assert not part(crowd_track, 6.5, 9).any(), "overlaps are not crowd audio"
    assert not part(other_track, 6.5, 9).any(), "overlaps are not dialogue audio"


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
