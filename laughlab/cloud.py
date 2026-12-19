"""laughlab's GPU steps, on Modal. Run each from a checkout or an install, after `laughlab upload`:

    modal run -m laughlab.cloud::label --train S01E03,S02E03 --valid S01E07,S02E06
    modal run --detach -m laughlab.cloud::train --run ft1
    modal run -m laughlab.cloud::listen --checkpoint ft1 --episode S02E05 --start 4:30
    modal run -m laughlab.cloud::clean --checkpoint ft1 --episodes S01E01,S01E02

Volume `laughlab`, one show per volume:
    audio/<episode>.mka                         an episode's first audio track, as uploaded
    dataset/train/<episode>/{crowd,other}.flac  laughs with nobody talking / talking with no laugh, silent elsewhere
    dataset/valid-src/<episode>/...             the same, for held-out episodes
    dataset/valid/<n>/{mixture,crowd,other}.wav validation mixes made from valid-src
    runs/<run>/                                 a training run's checkpoints and train.log
    clean/<episode>.ac3                         an episode without its laughs, for `laughlab add-track`
"""
import glob
import os
import shutil
import subprocess
import tempfile

import modal

VOLUME = "laughlab"
SR = 44100
BASE_MODEL = "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt"  # Mel-Roformer Crowd, aufr33 and viperx
BASE_URL = f"https://github.com/nomadkaraoke/python-audio-separator/releases/download/model-configs/{BASE_MODEL}"
BASE_SHA256 = "ca8799531fe51c94172cc047226209ed48bf7d8c02e04671795a15d2a1c318af"
BASE_PATH = f"/models/{BASE_MODEL}"
MSS_COMMIT = "bb773113b6c897491f163dc798f12287b333639f"  # ZFTurbo/Music-Source-Separation-Training


def audio_file(episode: str) -> str:
    return f"audio/{episode}.mka"


def clean_file(episode: str) -> str:
    return f"clean/{episode}.ac3"


app = modal.App("laughlab")
vol = modal.Volume.from_name(VOLUME, create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "ffmpeg", "libsndfile1", "curl")
    # Before the packages, so a change to them does not download the model again.
    .run_commands(f"curl -fsSL --create-dirs -o {BASE_PATH} {BASE_URL}",
                  f"echo '{BASE_SHA256}  {BASE_PATH}' | sha256sum -c")
    .pip_install(
        # The training code's dependencies without wxPython (a desktop GUI), at the versions our model was made with.
        "PyYAML==6.0.4", "librosa==0.11.0", "matplotlib==3.11.2", "ml_collections==1.1.0", "numpy==2.5.5",
        "omegaconf==2.4.0", "pandas==3.1.2", "requests==2.34.2", "soundfile==0.14.0", "torch==2.15.0",
        "filelock==4.4.1", "torchaudio==2.11.1", "tqdm==4.70.1", "audiomentations==0.43.1", "auraloss==0.4.0",
        "pedalboard==0.9.26", "torch-l1-snr==0.2.1", "torch-log-wmse==1.1.0", "wandb==0.31.3", "beartype==0.23.1",
        "einops==0.8.2", "packaging==26.4", "rotary-embedding-torch==0.9.2", "PoPE-pytorch==0.2.2",
    )
    .run_commands("git clone https://github.com/ZFTurbo/Music-Source-Separation-Training /mss",
                  f"git -C /mss checkout {MSS_COMMIT}")
    .add_local_file(os.path.join(os.path.dirname(__file__), "finetune.yaml"), "/mss/laughlab.yaml")
    .add_local_python_source("laughlab")
)
shared = dict(image=image, volumes={"/vol": vol}, memory=16384, timeout=3600)


def missing(paths: list[str]) -> list[str]:
    """The paths not on the volume, checked from your machine before any container starts."""
    present = set()
    for folder in {os.path.dirname(p) for p in paths}:
        try:
            present |= {entry.path for entry in vol.listdir(folder)}
        except modal.exception.NotFoundError:
            pass
    return [p for p in paths if p not in present]


def require_uploads(episodes: list[str]) -> None:
    gone = missing([audio_file(e) for e in episodes])
    if gone:
        raise SystemExit(f"not uploaded yet: {', '.join(gone)}; run `laughlab upload` on their files first")


def checkpoint_path(spec: str) -> str:
    """`ft1` is run ft1's best-scoring checkpoint; `ft1/<file>.ckpt` is that one checkpoint."""
    if spec.endswith(".ckpt"):
        path = f"/vol/runs/{spec}"
        if not os.path.exists(path):
            raise FileNotFoundError(f"runs/{spec} does not exist")
        return path
    found = glob.glob(f"/vol/runs/{spec}/*_sdr_*.ckpt")
    if not found:
        raise FileNotFoundError(f"runs/{spec} holds no scored checkpoints")
    return max(found, key=lambda p: float(p.rsplit("_sdr_", 1)[1][:-5]))


def separate(checkpoint: str, episode: str, work: str, start: float = 0, seconds: float = 0):
    """Decodes an uploaded episode, or `seconds` of it from `start`, and runs a checkpoint over it.
    Returns three WAVs in `work`: the mix, the crowd, and everything else."""
    os.makedirs(f"{work}/in")
    trim = ["-ss", str(start), "-t", str(seconds)] if seconds else []
    mix = f"{work}/in/{episode}.wav"
    subprocess.run(["ffmpeg", "-v", "error", *trim, "-i", f"/vol/{audio_file(episode)}",
                    "-ac", "2", "-ar", str(SR), mix], check=True)
    subprocess.run(["python", "inference.py", "--model_type", "mel_band_roformer",
                    "--config_path", "/mss/laughlab.yaml", "--start_check_point", checkpoint,
                    "--input_folder", f"{work}/in", "--store_dir", f"{work}/out",
                    "--extract_instrumental", "--disable_detailed_pbar"], cwd="/mss", check=True)
    return mix, f"{work}/out/{episode}/crowd.wav", f"{work}/out/{episode}/instrumental.wav"


@app.function(gpu="RTX-PRO-6000", max_containers=6, **shared)
def label_episode(episode: str, split: str) -> dict:
    import soundfile as sf
    from laughlab.spans import build_tracks

    with tempfile.TemporaryDirectory() as work:
        mix, crowd, other = (sf.read(p, dtype="float32")[0] for p in separate(BASE_PATH, episode, work))
    crowd_track, other_track, stats = build_tracks(mix, crowd, other, SR)
    for other in ("train", "valid-src"):  # an episode belongs to one split, the latest asked for
        shutil.rmtree(f"/vol/dataset/{other}/{episode}", ignore_errors=True)
    out = f"/vol/dataset/{split}/{episode}"
    os.makedirs(out)
    sf.write(f"{out}/crowd.flac", crowd_track, SR)
    sf.write(f"{out}/other.flac", other_track, SR)
    vol.commit()
    return {"episode": episode, "split": split, **stats}


@app.function(**shared)
def make_valid(count: int = 12, seconds: int = 30):
    """Mixes a stretch of crowd from one held-out episode with a stretch of dialogue from another."""
    import numpy as np
    import soundfile as sf

    rng = np.random.default_rng(0)
    sources = sorted(glob.glob("/vol/dataset/valid-src/*"))
    crowds = [sf.read(f"{s}/crowd.flac", dtype="float32")[0] for s in sources]
    others = [sf.read(f"{s}/other.flac", dtype="float32")[0] for s in sources]
    n = seconds * SR
    mixes = []
    for _ in range(count * 1000):
        crowd, other = crowds[rng.integers(len(sources))], others[rng.integers(len(sources))]
        i, j = rng.integers(len(crowd) - n), rng.integers(len(other) - n)
        c, o = crowd[i : i + n], other[j : j + n]
        if np.abs(c).mean() >= 1e-3 and np.abs(o).mean() >= 1e-3:  # some laughter and some talking
            mixes.append((c, o))
            if len(mixes) == count:
                break
    else:
        raise RuntimeError("the held-out episodes hold too little laughter or talking to make validation mixes")
    shutil.rmtree("/vol/dataset/valid", ignore_errors=True)
    for k, (c, o) in enumerate(mixes):
        out = f"/vol/dataset/valid/{k:02d}"
        os.makedirs(out)
        sf.write(f"{out}/crowd.wav", c, SR)
        sf.write(f"{out}/other.wav", o, SR)
        sf.write(f"{out}/mixture.wav", c + o, SR)
    vol.commit()


@app.local_entrypoint()
def label(train: str, valid: str):
    """Turns uploaded episodes into training audio (`train`) and validation mixes (`valid`), comma-separated."""
    jobs = [(e, "train") for e in train.split(",")] + [(e, "valid-src") for e in valid.split(",")]
    require_uploads([e for e, _ in jobs])
    for stats in label_episode.starmap(jobs):
        print(stats, flush=True)
    make_valid.remote()
    print("validation mixes made", flush=True)


@app.function(image=image, gpu="H100!", volumes={"/vol": vol}, cpu=8, memory=32768, timeout=24 * 3600)
def train(run: str, batch_size: int = 4, num_steps: int = 500, num_epochs: int = 30, start_from: str = "",
          focus_overlaps: bool = False, pre_valid: bool = False):
    """Fine-tunes the published crowd model, or `start_from` (see checkpoint_path). A round is `num_steps` batches,
    then a validation pass; a checkpoint is kept whenever the validation score improves. Results go to runs/<run>."""
    import yaml

    shutil.copytree("/vol/dataset", "/tmp/dataset")  # training reads random stretches; local disk is faster
    with open("/mss/laughlab.yaml") as f:
        config = yaml.load(f, Loader=yaml.FullLoader)
    config["training"].update(batch_size=batch_size, num_steps=num_steps, num_epochs=num_epochs)
    if focus_overlaps:
        # Every example holds a laugh, and a laugh may be up to 13 dB (2.25 / 0.5) louder than the voice under it.
        config["audio"]["min_mean_abs"] = 0.001
        config["augmentations"]["loudness_max"] = 2.25
    with open("/tmp/config.yaml", "w") as f:
        yaml.dump(config, f)
    start = checkpoint_path(start_from) if start_from else BASE_PATH
    out = f"/vol/runs/{run}"
    os.makedirs(out, exist_ok=True)
    cmd = ["python", "train.py", "--model_type", "mel_band_roformer", "--config_path", "/tmp/config.yaml",
           "--start_check_point", start, "--results_path", out,
           "--data_path", "/tmp/dataset/train", "--valid_path", "/tmp/dataset/valid", "--dataset_type", "1",
           "--num_workers", "8", "--device_ids", "0", "--metrics", "sdr", "--metric_for_scheduler", "sdr"]
    if pre_valid:
        cmd.append("--pre_valid")
    with open(f"{out}/train.log", "w") as log:  # Modal saves the volume as the run goes and when it ends
        code = subprocess.run(cmd, cwd="/mss", stdout=log, stderr=subprocess.STDOUT).returncode
    if code:
        with open(f"{out}/train.log") as log:
            tail = log.read()[-3000:]
        raise RuntimeError(f"training stopped with exit code {code}; the end of runs/{run}/train.log:\n{tail}")


@app.function(gpu="RTX-PRO-6000", **shared)
def excerpt(checkpoint: str, episode: str, start: float, seconds: float) -> tuple[bytes, bytes]:
    """A stretch of an uploaded episode as FLAC, as it is and with a checkpoint's laughs removed."""
    with tempfile.TemporaryDirectory() as work:
        mix, _, cleaned = separate(checkpoint_path(checkpoint), episode, work, start, seconds)
        flacs = []
        for wav in (mix, cleaned):
            subprocess.run(["ffmpeg", "-v", "error", "-i", wav, wav + ".flac"], check=True)
            with open(wav + ".flac", "rb") as f:
                flacs.append(f.read())
    return flacs[0], flacs[1]


@app.local_entrypoint()
def listen(checkpoint: str, episode: str, start: str = "0", seconds: float = 60):
    """Saves <episode>-<start>-original.flac and <episode>-<start>-<checkpoint>.flac here, to compare by ear.
    `start` is seconds or m:ss."""
    require_uploads([episode])
    at = sum(float(x) * 60 ** i for i, x in enumerate(reversed(start.split(":"))))
    original, cleaned = excerpt.remote(checkpoint, episode, at, seconds)
    name = f"{episode}-{start.replace(':', 'm')}"
    for suffix, data in (("original", original), (checkpoint.removesuffix(".ckpt").replace("/", "-"), cleaned)):
        with open(f"{name}-{suffix}.flac", "wb") as f:
            f.write(data)
        print("wrote", f"{name}-{suffix}.flac", flush=True)


@app.function(gpu="RTX-PRO-6000", max_containers=8, **shared)
def clean_episode(checkpoint: str, episode: str) -> str:
    """Removes the laughs from an uploaded episode and writes clean/<episode>.ac3: stereo AC3 at 48 kHz and
    224 kb/s, a format every TV and soundbar plays."""
    os.makedirs("/vol/clean", exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        _, _, cleaned = separate(checkpoint_path(checkpoint), episode, work)
        subprocess.run(["ffmpeg", "-v", "error", "-i", cleaned, "-c:a", "ac3", "-ar", "48000", "-b:a", "224k",
                        "-y", f"/vol/{clean_file(episode)}"], check=True)
    vol.commit()
    return episode


@app.local_entrypoint()
def clean(checkpoint: str, episodes: str):
    """Cleans uploaded episodes (comma-separated) in parallel. `laughlab add-track` then adds them to the files."""
    require_uploads(episodes.split(","))
    for episode in clean_episode.starmap([(checkpoint, e) for e in episodes.split(",")]):
        print("cleaned", episode, flush=True)
