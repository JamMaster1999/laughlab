"""Adds an audio track to a Matroska file in place, with mkvmerge."""
import json
import os
import subprocess
from typing import NamedTuple

TITLE = "No laughs"
LANGUAGE = "eng"
TOLERANCE_S = 0.1  # a track short by more than this, from gaps in the audio it was made from, plays out of sync


class Probe(NamedTuple):
    seconds: float      # the whole file
    audio_start: float  # where its first audio track starts; it can start after the video
    audio: list[dict]   # its audio tracks, as mkvmerge numbers them


def probe(path: str) -> Probe:
    """A Matroska file as mkvmerge, the tool that rewrites it, reads it."""
    info = json.loads(subprocess.run(["mkvmerge", "-J", path], capture_output=True, text=True, check=True).stdout)
    if info["container"]["type"] != "Matroska":
        raise ValueError(f"{path}: only Matroska files can take the track")
    audio = [t for t in info["tracks"] if t["type"] == "audio"]
    return Probe(info["container"]["properties"]["duration"] / 1e9,
                 audio[0]["properties"].get("minimum_timestamp", 0) / 1e9, audio)


def duration(path: str) -> float:
    """A raw AC3 file's length, from ffprobe: mkvmerge reports none for it."""
    out = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_entries", "format=duration", path],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def audio_end(path: str, seconds: float) -> float:
    """Where a file's first audio track ends, which can be before the picture does. Reads only the last minute."""
    packets = subprocess.run(["ffprobe", "-v", "quiet", "-select_streams", "a:0", "-read_intervals",
                              f"{max(0.0, seconds - 60)}%", "-show_entries", "packet=pts_time,duration_time",
                              "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout.split()
    if not packets:
        raise ValueError(f"{path}: its first audio track ends over a minute before the file does")
    pts, length = packets[-1].split(",")[:2]
    return float(pts) + float(length)


def check(video: str, track: str) -> Probe:
    """Refuses a pair that does not belong together: a track must be as long as the episode's own audio."""
    before = probe(video)
    audio_s, track_s = audio_end(video, before.seconds) - before.audio_start, duration(track)
    if abs(track_s - audio_s) > TOLERANCE_S:
        raise ValueError(f"{video}: its audio lasts {audio_s:.2f} s and the track {track_s:.2f} s; the track was "
                         "made from another release, or from audio with gaps")
    return before


def add_track(video: str, track: str, title: str = TITLE, language: str = LANGUAGE) -> None:
    """Gives `video` the audio in `track` as an audio track named `title`, after the file's own audio. An earlier
    track of that name is replaced, but never the file's first audio track. The file is rewritten next to itself,
    checked, then swapped in. Nothing is re-encoded, tracks of each type keep their order and default flags, and
    the new track is never the default."""
    before = check(video, track)
    old = [t["id"] for t in before.audio[1:] if t["properties"].get("track_name") == title]
    part = video + ".part"
    try:
        result = subprocess.run(
            ["mkvmerge", "--quiet", "-o", part, *(["--audio-tracks", "!" + ",".join(map(str, old))] if old else []),
             video,
             # The track starts where the episode's own audio does: cleaning drops that offset.
             "--sync", f"0:{round(before.audio_start * 1000)}", "--language", f"0:{language}",
             "--track-name", f"0:{title}", "--default-track-flag", "0:no", track],
            capture_output=True, text=True)
        if result.returncode > 1:  # 1 means warnings only
            raise RuntimeError(f"{video}: mkvmerge failed: {(result.stdout + result.stderr).strip()}")
        after = probe(part)
        if len(after.audio) != len(before.audio) - len(old) + 1 or abs(after.seconds - before.seconds) > TOLERANCE_S:
            raise RuntimeError(f"{video}: the rewritten copy has {len(after.audio)} audio tracks and lasts "
                               f"{after.seconds:.1f} s; the original is untouched")
        st = os.stat(video)
        os.chmod(part, st.st_mode)
        if os.name == "posix":
            try:
                os.chown(part, st.st_uid if os.geteuid() == 0 else -1, st.st_gid)
            except PermissionError:
                pass  # not a member of the file's group; the copy keeps ours
        os.replace(part, video)
    finally:
        if os.path.exists(part):
            os.remove(part)
