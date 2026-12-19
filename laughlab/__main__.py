"""laughlab's local steps: copy episodes' audio to Modal, and put the cleaned tracks back into the episodes.
The GPU steps in between run on Modal: `modal run -m laughlab.cloud::<step>`."""
import argparse
import os
import re
import subprocess
import tempfile

from . import __version__
from .mux import LANGUAGE, TITLE, add_track, check


def episode_id(path: str) -> str:
    """S01E03 for 'Show - s1e03 - Title.mkv'. Every step names episodes this way."""
    m = re.search(r"[Ss](\d{1,2})[Ee](\d{2,3})", os.path.basename(path))
    if not m:
        raise SystemExit(f"{path}: no SxxEyy in the file name")
    return f"S{int(m.group(1)):02d}E{m.group(2)}"


def episodes(files: list[str]) -> dict[str, str]:
    """Each file by its episode. Two files of one episode would overwrite each other on the volume."""
    found = {}
    for f in files:
        ep = episode_id(f)
        if ep in found:
            raise SystemExit(f"{found[ep]} and {f} are both {ep}")
        found[ep] = f
    return found


def upload(files: list[str]) -> None:
    from .cloud import audio_file, vol

    with tempfile.TemporaryDirectory() as tmp:
        for ep, f in episodes(files).items():
            audio = os.path.join(tmp, f"{ep}.mka")
            # The first audio track as it is: no re-encoding, so the model hears what the file holds.
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", f, "-map", "0:a:0", "-c", "copy", "-y", audio],
                           check=True)
            with vol.batch_upload(force=True) as batch:
                batch.put_file(audio, f"/{audio_file(ep)}")
            os.remove(audio)
            print(ep, flush=True)


def add_tracks(files: list[str], title: str, language: str) -> None:
    """Fetches every track and checks every pair before it rewrites any file."""
    from .cloud import clean_file, missing, vol

    todo = episodes(files)
    gone = missing([clean_file(ep) for ep in todo])
    if gone:
        raise SystemExit(f"not cleaned yet: {', '.join(gone)}; run the clean step for them first")
    with tempfile.TemporaryDirectory() as tmp:
        tracks = {ep: os.path.join(tmp, f"{ep}.ac3") for ep in todo}
        for ep, f in todo.items():
            with open(tracks[ep], "wb") as out:
                for chunk in vol.read_file(clean_file(ep)):
                    out.write(chunk)
            try:
                check(f, tracks[ep])
            except ValueError as e:
                raise SystemExit(str(e))
        for ep, f in todo.items():
            add_track(f, tracks[ep], title, language)
            print(ep, flush=True)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="laughlab", description=__doc__)
    parser.add_argument("--version", action="version", version=f"laughlab {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    up = commands.add_parser("upload", help="copy episodes' first audio track to the Modal volume")
    up.add_argument("files", nargs="+", metavar="EPISODE.mkv")
    add = commands.add_parser("add-track", help="add each episode's cleaned track, made by the clean step")
    add.add_argument("files", nargs="+", metavar="EPISODE.mkv")
    add.add_argument("--title", default=TITLE, help=f"the track's name; a track of this name is replaced "
                                                    f"(default: {TITLE})")
    add.add_argument("--language", default=LANGUAGE, help=f"ISO 639-2 language code (default: {LANGUAGE})")
    args = parser.parse_args(argv)
    if args.command == "upload":
        upload(args.files)
    else:
        add_tracks(args.files, args.title, args.language)


if __name__ == "__main__":
    main()
