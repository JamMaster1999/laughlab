# Cleaning a show, step by step

The README's quick start shows the commands. This guide covers the choices behind them.

- [Before you start](#before-you-start)
- [Choosing episodes](#choosing-episodes)
- [Labeling](#labeling)
- [Training](#training)
- [Listening](#listening)
- [Cleaning and adding the track](#cleaning-and-adding-the-track)
- [What it costs](#what-it-costs)
- [Cleaning up](#cleaning-up)

## Before you start

Your episodes need to be Matroska (`.mkv`) files with `SxxEyy` in their names. laughlab cleans each file's first audio track. That track should be the show's main mix in the language you watch, not a commentary.

laughlab keeps everything in one Modal volume called `laughlab`, and names episodes there by `SxxEyy` alone. Work on one show at a time. Before you start a second show, delete the first show's folders from the volume, or the episodes will mix.

## Choosing episodes

You need three sets of episodes. Keep each episode in one set only.

**Training episodes.** Spread them over the show's whole run, because the sound changes between seasons. A show can change mixers, studios, or move from stereo to 5.1. Three episodes a season worked well for us, 24 in all.

**Two validation episodes.** Pick them from different eras of the show. `label` cuts twelve 30-second test mixes from them. Each mix pairs laughter with talking, and each can come from either episode. A fixed random seed builds the same mixes every time, so scores from different runs compare fairly.

**Listening episodes.** Find a minute or two where laughs land right on lines. Fast back-and-forth scenes usually have several. These minutes decide which checkpoint you keep, so leave their episodes out of the other two sets.

## Labeling

```bash
modal run -m laughlab.cloud::label --train S01E03,S01E11,S01E18,S02E03,S02E11,S02E18 --valid S01E07,S02E06
```

laughlab sorts every tenth of a second of an episode into laughter, talking or neither. It uses the published model's two outputs: the crowd, and everything else. The thresholds are constants at the top of [`laughlab/spans.py`](../laughlab/spans.py).

| Setting | Default | Meaning |
|---|---|---|
| `LAUGH_MIN_DB` | -12 dB | Laughter is at least this loud, against the episode's average level |
| `LAUGH_MARGIN_DB` | 18 dB | Laughter is this much louder than everything else |
| `QUIET_CROWD_DB` | -32 dB | Talking counts when the crowd is quieter than this |
| `OTHER_MARGIN_DB` | 30 dB | Talking also counts when it's this much louder than the crowd |
| `MIN_LAUGH_S`, `MIN_OTHER_S` | 0.5 s, 1 s | Shorter moments are dropped |
| `TRIM_S`, `FADE_S` | 0.1 s, 20 ms | Trimmed from each end of a moment, then faded in and out |

Levels count from each episode's own average, because a show's mix drifts over the years. In our example, the 5.1 seasons sat about 8 dB lower than the stereo ones once downmixed. Fixed levels missed many of their laughs.

Each episode reports what it gave, in seconds:

```
{'episode': 'S01E03', 'split': 'train', 'seconds': 1290, 'laugh_s': 148, 'other_s': 520}
```

A 22-minute episode usually gives a few minutes of laughter and around ten of talking. An episode that gives much less laughter may just be a quiet one. Listen to it before you change any threshold.

## Training

```bash
modal run --detach -m laughlab.cloud::train --run ft1
modal volume get laughlab runs/ft1/train.log -
```

A round is 500 batches of 4 examples, then a validation pass. The default 30 rounds take about three hours on an H100. `--detach` keeps the run going after you close the terminal. Each finished round adds an `Instr crowd sdr` line to the log. laughlab keeps a checkpoint whenever that score improves.

When the first run has a checkpoint you like, start the second run from it:

```bash
modal run --detach -m laughlab.cloud::train --run ft2 --start-from ft1 --focus-overlaps
```

`--start-from ft1` takes the run's best-scoring checkpoint. To start from a particular one, name its file, as in `ft1/model_mel_band_roformer_ep_14_sdr_21.8915.ckpt`. `modal volume ls laughlab runs/ft1` lists them.

`train` takes these options:

- `--num-epochs`, `--num-steps`, `--batch-size`: rounds, batches a round and examples a batch (30, 500, 4).
- `--pre-valid`: score the starting checkpoint before the first round.

Only rounds that improve the score get their own checkpoint. `runs/<run>/last_mel_band_roformer.ckpt` holds the latest round, and the next round overwrites it. To keep a round that scored lower, copy it while it's the latest:

```bash
modal volume cp laughlab runs/ft2/last_mel_band_roformer.ckpt runs/ft2/round_15.ckpt
```

## Listening

```bash
modal run -m laughlab.cloud::listen --checkpoint ft1 --episode S02E05 --start 4:30
```

This writes two FLAC files to the current folder: the original minute, and the same minute cleaned by the checkpoint. `--checkpoint` takes a run's best checkpoint or a particular file, as in training. `--seconds` changes the length, 60 by default. Compare checkpoints on the same minute, and listen to the lines spoken over laughs first.

## Cleaning and adding the track

```bash
modal run -m laughlab.cloud::clean --checkpoint ft2 --episodes S01E01,S01E02,S01E03
laughlab add-track ~/TV/Show/Season\ 01/*S01E0[1-3]*.mkv
```

`clean` works on up to eight episodes at once. `add-track` then downloads every cleaned track, about 40 MB each. It checks them all before it changes a single file. Each track must match its episode's audio to a tenth of a second. Otherwise it would drift out of sync.

`add-track` writes each new file next to the old one as `<name>.part`, then swaps them. You need free space for one more copy of your largest episode.

Running `add-track` again with the same `--title` replaces the track. `--language` sets the track's language code, `eng` by default.

Plex shows the new track after its next library scan. Choose "Analyze" on an episode to show it right away.

## What it costs

These are Modal's prices in December 2026.

| Step | GPU | Cost |
|---|---|---|
| Label | RTX PRO 6000 | 5–6.5¢ an episode |
| Train | H100 | about $12.50 for 30 rounds |
| Listen | RTX PRO 6000 | about 4¢ |
| Clean | RTX PRO 6000 | 5–6.5¢ an episode |

Training runs at about 1.9 steps a second on an H100, which comes to $0.64 per 1,000 steps. Cleaning takes about two seconds per minute of audio. Most of an episode's cost goes to starting the container and loading the model.

Our example took two full training runs, many listening tests and 177 cleaned episodes. It came to about $45.

## Cleaning up

The volume keeps the uploaded audio, the training set, every checkpoint and the cleaned tracks until you delete them. Once every episode has its track, delete the uploaded and cleaned audio:

```bash
modal volume rm -r laughlab audio
modal volume rm -r laughlab clean
```

Keep the checkpoint you use, and `dataset` if you might train further. Keep the training audio, and any checkpoint trained on it, to yourself. The episodes are someone else's work.
