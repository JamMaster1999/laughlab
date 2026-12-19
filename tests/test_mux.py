"""Adding a track to an episode file. Needs ffmpeg, ffprobe, mkvmerge and mkvpropedit; skips itself without them."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from laughlab.mux import add_track

SECONDS = 40


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)


def episode(folder, extra="cover", audio_delay=0.0, audio_seconds=SECONDS):
    """A 40-second episode with one sparse stream: a cover image or a subtitle track with two lines. Either once
    made ffmpeg write a new track after the whole video."""
    path = os.path.join(folder, "Show - S01E01 - Pilot.mkv")
    if extra == "cover":
        sparse = os.path.join(folder, "cover.png")
        ffmpeg("-f", "lavfi", "-i", "color=red:s=32x32", "-frames:v", "1", sparse)
        sparse_args = ["-c:v:1", "png", "-disposition:v:1", "attached_pic"]
    else:
        sparse = os.path.join(folder, "signs.srt")
        with open(sparse, "w") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nOne\n\n2\n00:00:30,000 --> 00:00:31,000\nTwo\n")
        sparse_args = ["-c:s", "srt"]
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=s=320x240:r=24:d={SECONDS}",
           "-itsoffset", str(audio_delay), "-f", "lavfi", "-i", f"sine=frequency=440:duration={audio_seconds}",
           "-i", sparse, "-map", "0", "-map", "1", "-map", "2", "-c:v:0", "mpeg4", "-b:v:0", "2M", "-c:a", "ac3",
           *sparse_args, "-disposition:a:0", "default", path)
    return path


def cleaned(folder, video, name="clean.ac3", frequency=880):
    """A track made the way the clean step makes one: from the episode's audio, decoded, so it starts at zero."""
    path = os.path.join(folder, name)
    ffmpeg("-i", video, "-map", "0:a:0", "-af", f"volume=0,aeval=sin({frequency}*2*PI*t)|sin({frequency}*2*PI*t)",
           "-ar", "48000", "-c:a", "ac3", path)
    return path


def audio_streams(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-select_streams", "a",
                          "-show_entries", "stream=start_time:stream_disposition=default:stream_tags=title", path],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)["streams"]


def packet_positions(path, stream):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "packet=pos",
                          "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout
    return [int(line) for line in out.split()]


def audio_md5(path, stream):
    data = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", f"0:{stream}", "-c", "copy", "-f", "ac3", "-"],
                          capture_output=True, check=True).stdout
    return hashlib.md5(data).hexdigest()


def test_the_new_track_is_added_after_the_original_and_is_not_the_default():
    with tempfile.TemporaryDirectory() as tmp:
        video = episode(tmp)
        original = audio_md5(video, "a:0")
        add_track(video, cleaned(tmp, video))
        first, new = audio_streams(video)
        assert new["tags"]["title"] == "No laughs", f"the new track is named: {new}"
        assert first["disposition"]["default"] == 1 and new["disposition"]["default"] == 0, "the original stays default"
        assert audio_md5(video, "a:0") == original, "the original audio is copied untouched"


def test_the_new_track_sits_next_to_the_video_not_at_the_end():
    for extra in ("cover", "subtitles"):
        with tempfile.TemporaryDirectory() as tmp:
            video = episode(tmp, extra)
            add_track(video, cleaned(tmp, video))
            positions, size = packet_positions(video, "a:1"), os.path.getsize(video)
            biggest_jump = max(b - a for a, b in zip(positions, positions[1:]))
            assert positions[0] < size / 10, f"with {extra}, the track starts at byte {positions[0]} of {size}"
            assert biggest_jump < size / 10, f"with {extra}, the track jumps {biggest_jump} of {size} bytes"


def test_the_new_track_starts_with_the_episodes_audio_when_that_starts_late():
    with tempfile.TemporaryDirectory() as tmp:
        video = episode(tmp, audio_delay=0.5)
        add_track(video, cleaned(tmp, video))
        first, new = (float(s["start_time"]) for s in audio_streams(video))
        assert first > 0.4, f"the test episode's audio should start late, not at {first}"
        assert abs(new - first) < 0.03, f"the new track starts at {new} s, the original at {first} s"


def test_audio_that_ends_before_the_picture_takes_its_track():
    with tempfile.TemporaryDirectory() as tmp:
        video = episode(tmp, audio_seconds=SECONDS - 10)
        add_track(video, cleaned(tmp, video))
        assert len(audio_streams(video)) == 2, "a track as long as the audio fits, though the picture runs longer"


def test_adding_again_replaces_the_track():
    with tempfile.TemporaryDirectory() as tmp:
        video = episode(tmp)
        add_track(video, cleaned(tmp, video, "first.ac3", 880))
        second = cleaned(tmp, video, "second.ac3", 660)
        add_track(video, second)
        assert len(audio_streams(video)) == 2, "still one original and one added track"
        with open(second, "rb") as f:
            assert audio_md5(video, "a:1") == hashlib.md5(f.read()).hexdigest(), "the added track is the newer one"


def test_a_track_of_another_length_is_refused_and_the_file_left_alone():
    for seconds in (SECONDS - 0.5, SECONDS + 5):
        with tempfile.TemporaryDirectory() as tmp:
            video = episode(tmp)
            before = os.path.getsize(video)
            track = os.path.join(tmp, "other.ac3")
            ffmpeg("-f", "lavfi", "-i", f"sine=duration={seconds}", "-c:a", "ac3", track)
            try:
                add_track(video, track)
                raise AssertionError(f"a {seconds} s track was accepted for a {SECONDS} s episode")
            except ValueError:
                pass
            assert os.path.getsize(video) == before and not os.path.exists(video + ".part"), "nothing changed"


def test_a_title_shared_with_the_episodes_own_audio_never_replaces_it():
    with tempfile.TemporaryDirectory() as tmp:
        video = episode(tmp)
        subprocess.run(["mkvpropedit", "-q", video, "--edit", "track:a1", "--set", "name=English"], check=True)
        original = audio_md5(video, "a:0")
        add_track(video, cleaned(tmp, video), title="English")
        assert len(audio_streams(video)) == 2, "the episode's own audio is kept next to the new track"
        assert audio_md5(video, "a:0") == original, "the episode's own audio is still first and untouched"


def test_only_matroska_files_take_the_track():
    with tempfile.TemporaryDirectory() as tmp:
        video = os.path.join(tmp, "Show - S01E01 - Pilot.mp4")
        ffmpeg("-i", episode(tmp), "-map", "0:0", "-map", "0:1", "-c", "copy", video)
        try:
            add_track(video, cleaned(tmp, video))
            raise AssertionError("an .mp4 was rewritten")
        except ValueError:
            pass


if __name__ == "__main__":
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe", "mkvmerge", "mkvpropedit")):
        print("skip: needs ffmpeg, ffprobe, mkvmerge and mkvpropedit")
        sys.exit(0)
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
