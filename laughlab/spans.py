"""Split an episode into training audio: laughs with nobody talking, and talking with no laugh.

The crowd model's two stems decide where each kind of moment is. The training audio itself is always cut from the
episode's original sound, so the model learns from untouched voices, never from its own mistakes. Moments where a
laugh and a voice overlap go to neither track: there the model's answer is the thing we are trying to improve.
"""
import numpy as np

FRAME_S = 0.1
# Loudness limits count from the episode's average level: the 5.1 seasons, downmixed, sit 8 dB below the stereo ones.
LAUGH_MIN_DB = -12.0  # a frame of laughter is at least this loud...
LAUGH_MARGIN_DB = 18.0  # ...and this much louder than everything else
QUIET_CROWD_DB = -32.0  # below this the crowd counts as silent
OTHER_MARGIN_DB = 30.0  # or the rest is this much louder than the crowd
MIN_LAUGH_S, MIN_OTHER_S = 0.5, 1.0
TRIM_S = 0.1  # stems bleed near the edges of a moment
FADE_S = 0.02


def frame_db(x: np.ndarray, sr: int) -> np.ndarray:
    hop = int(sr * FRAME_S)
    n = len(x) // hop
    frames = x[: n * hop].reshape(n, hop, -1)
    return 10 * np.log10((frames.astype(np.float64) ** 2).mean(axis=(1, 2)) + 1e-12)


def keep_runs(mask: np.ndarray, min_frames: int, trim_frames: int) -> np.ndarray:
    out = np.zeros_like(mask)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(np.int8), [0]))))
    for start, end in zip(edges[::2], edges[1::2]):
        if end - start >= min_frames:
            out[start + trim_frames : end - trim_frames] = True
    return out


def to_gain(mask: np.ndarray, n: int, sr: int) -> np.ndarray:
    """Per-sample gain: 1 inside the mask, 0 outside, with linear fades at the edges."""
    gain = np.repeat(mask.astype(np.float64), int(sr * FRAME_S))
    gain = np.pad(gain, (0, n - len(gain)))
    k = int(sr * FADE_S)
    total = np.cumsum(np.concatenate(([0.0], gain)))
    smooth = (total[k:] - total[:-k]) / k
    return np.pad(smooth, (k // 2, k - 1 - k // 2)).astype(np.float32)


def build_tracks(mix: np.ndarray, crowd: np.ndarray, other: np.ndarray, sr: int):
    """Returns (crowd_track, other_track, stats). Both tracks have the length and shape of `mix`."""
    n = min(len(mix), len(crowd), len(other))
    mix = mix[:n]
    level = 10 * np.log10((mix.astype(np.float64) ** 2).mean() + 1e-12)
    crowd_db, other_db = frame_db(crowd[:n], sr) - level, frame_db(other[:n], sr) - level
    laugh = (crowd_db > LAUGH_MIN_DB) & (crowd_db - other_db >= LAUGH_MARGIN_DB)
    talk = (crowd_db < QUIET_CROWD_DB) | (other_db - crowd_db >= OTHER_MARGIN_DB)
    trim = int(TRIM_S / FRAME_S)
    laugh = keep_runs(laugh, int(MIN_LAUGH_S / FRAME_S), trim)
    talk = keep_runs(talk, int(MIN_OTHER_S / FRAME_S), trim)
    stats = {"seconds": n // sr, "laugh_s": int(laugh.sum() * FRAME_S), "other_s": int(talk.sum() * FRAME_S)}
    return mix * to_gain(laugh, n, sr)[:, None], mix * to_gain(talk, n, sr)[:, None], stats
