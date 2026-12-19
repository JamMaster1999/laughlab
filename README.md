# laughlab

Multi-camera sitcoms carry a studio audience: a laugh after every line, often on top of the next one. The laughter
is mixed into the same channels as the dialogue, so no channel trick removes it. Models that separate crowds from
speech remove most of it. But when a laugh lands on a line, the voice under it comes out muddy, and those are the
moments a viewer notices.

laughlab fine-tunes such a model on the show itself, then gives every episode a second audio track without the
laughs. The training data comes from the episodes; nobody marks a single laugh by hand. The original track stays
first and stays the default, so the file plays as before until someone picks "No laughs".

It works on any show taped in front of an audience. Our worked example is the first eight seasons of *Two and a
Half Men*, 177 episodes, checked by ear on a TV: on held-out test mixes, the model's score rose from 15.3 to
22.3 dB. [Results](#results) has the numbers, and [Limits](#limits) says where it still fails.

## How it works

1. **Label.** The published crowd model ([Mel-Roformer Crowd](#credits)) splits each training episode into crowd
   and everything else. Where its crowd stem is loud and nothing else is, the moment becomes crowd training audio.
   Where people talk with no crowd at all, it becomes dialogue training audio. Both are cut from the episode's
   original sound, so the model learns from untouched voices, never from its own mistakes. Moments where a laugh
   and a voice overlap go to neither: there the model's answer is the thing to improve.
2. **Train.** Training mixes random stretches of crowd and dialogue at random levels. That makes overlaps whose
   right answer is known exactly. A second run then trains only on stretches that hold a laugh, with laughs up to
   13 dB louder than the voice under them.
3. **Listen.** Pick a checkpoint by ear. The validation score barely moves after the first rounds, and it does not
   track how a line spoken over a laugh sounds.
4. **Clean.** The chosen checkpoint removes the laughs from whole episodes. The result is stereo AC3, a format
   every TV and soundbar plays.
5. **Add the track.** Each episode file is rewritten with the new track after its own audio. Nothing is
   re-encoded. Before any file changes, each track must match the length of its episode's audio to a tenth of a
   second. That catches a track made from another release, or from a damaged file with gaps in its audio, which would
   drift out of sync. The new track starts where the episode's own audio starts, and each copy is checked
   before it replaces the original.

Labeling, training and cleaning run on GPUs at [Modal](https://modal.com). Your machine only reads and writes the
episode files.

## Install

You need:

- Python 3.11 or newer
- [ffmpeg](https://ffmpeg.org) with ffprobe, on the PATH
- mkvmerge from [MKVToolNix](https://mkvtoolnix.download), on the PATH: `brew install mkvtoolnix` on a Mac; the
  [downloads page](https://mkvtoolnix.download/downloads.html) lists packages for Linux and Windows
- a [Modal](https://modal.com) account
- the show as Matroska (`.mkv`) files with `SxxEyy` in their names, as Plex names them

From a checkout:

```bash
pip install .
modal setup
```

That installs the `laughlab` command and Modal's CLI, and signs the CLI in.

## Quick start

Copy the audio of the episodes you will train on, and of those you want cleaned, to a Modal volume named
`laughlab`. Only each file's first audio track is copied, and it is not re-encoded:

```bash
laughlab upload ~/TV/Show/Season\ 0*/*.mkv
```

Label training episodes and two held-out ones. Spread them over the whole run of the show: a late season can sound
different from the pilot. Three episodes a season worked for us. Keep the episodes you will judge by ear out of both
lists.

```bash
modal run -m laughlab.cloud::label --train S01E03,S01E11,S01E18,S02E03,S02E11,S02E18 --valid S01E07,S02E06
```

Each episode reports its length and how much of it became training audio. A 22-minute episode in our example gave
about two and a half minutes of laughter alone and almost nine of talking alone:

```
{'episode': 'S01E03', 'split': 'train', 'seconds': 1290, 'laugh_s': 148, 'other_s': 520}
```

Train. A round is 500 batches and a validation pass; 30 rounds take about three hours on an H100. `--detach` lets
the run go on after you close the terminal:

```bash
modal run --detach -m laughlab.cloud::train --run ft1
modal volume get laughlab runs/ft1/train.log -    # each finished round logs "Instr crowd sdr"
```

Listen to a minute where laughs land on lines. `--checkpoint ft1` takes the run's best-scoring checkpoint;
`ft1/<file>.ckpt` takes that one:

```bash
modal run -m laughlab.cloud::listen --checkpoint ft1/model_mel_band_roformer_ep_14_sdr_21.8915.ckpt \
    --episode S02E05 --start 4:30
```

```
wrote S02E05-4m30-original.flac
wrote S02E05-4m30-ft1-model_mel_band_roformer_ep_14_sdr_21.8915.flac
```

Then train a second run from the checkpoint you liked, on the overlaps:

```bash
modal run --detach -m laughlab.cloud::train --run ft2 \
    --start-from ft1/model_mel_band_roformer_ep_14_sdr_21.8915.ckpt --focus-overlaps
```

Clean episodes with the checkpoint you pick, in parallel, and add the tracks to the files:

```bash
modal run -m laughlab.cloud::clean --checkpoint ft2/model_mel_band_roformer_ep_28_sdr_22.3416.ckpt \
    --episodes S01E01,S01E02,S01E03
laughlab add-track ~/TV/Show/Season\ 01/*S01E0[1-3]*.mkv
```

`add-track` fetches every track to a temporary folder, about 40 MB an episode, and checks it against its episode
before it changes any file. It stops if an episode has not been cleaned yet. It writes each file next to itself
as `<name>.part`, so it needs room for one more copy of the largest episode. mkvmerge needs little memory,
except for files that store a cover image as a video track: for one of our 2.2 GB episodes it held 0.7 GB.

Running `add-track` again with the same `--title` replaces the track instead of adding a second one. `--title`
and `--language` set the track's name and language.

In Plex, scan the library or use "Analyze" on the episodes; the track then shows in the audio menu.

## The steps in detail

| Step | Command | Runs on | Cost |
|---|---|---|---|
| Upload | `laughlab upload FILES` | your machine | — |
| Label | `modal run -m laughlab.cloud::label --train EPS --valid EPS` | RTX PRO 6000 | about 6.5¢ an episode |
| Train | `modal run --detach -m laughlab.cloud::train --run NAME` | H100 | about $12.50 for 30 rounds |
| Listen | `modal run -m laughlab.cloud::listen --checkpoint CKPT --episode EP --start M:SS` | RTX PRO 6000 | about 4¢ |
| Clean | `modal run -m laughlab.cloud::clean --checkpoint CKPT --episodes EPS` | RTX PRO 6000 | about 6.5¢ an episode |
| Add the track | `laughlab add-track FILES` | your machine | — |

Costs are Modal's prices in December 2026. Our worked example, with two full training runs, many listening tests
and 177 cleaned episodes, came to about $45.

`train` takes these options:

- `--start-from CKPT`: start from a checkpoint instead of the published model.
- `--focus-overlaps`: train only on stretches that hold a laugh, with laughs up to 13 dB above the voice.
- `--num-epochs`, `--num-steps`, `--batch-size`: rounds, batches per round and examples per batch (30, 500, 4).
- `--pre-valid`: score the starting checkpoint before the first round.

A checkpoint is kept only when the validation score improves. `runs/<run>/last_mel_band_roformer.ckpt` holds the
latest round and is overwritten by the next. To keep a round that scored lower, copy it while it is the latest:

```bash
modal volume cp laughlab runs/ft2/last_mel_band_roformer.ckpt runs/ft2/round_15.ckpt
```

The top of [`laughlab/cloud.py`](laughlab/cloud.py) describes the volume's layout.

## Results

Our worked example, *Two and a Half Men*: some seasons in stereo, the later ones in 5.1, downmixed for the model.
Scores are SDR in dB on twelve 30-second mixes of crowd and dialogue from two held-out episodes. Higher is better.

| Model | Score | By ear |
|---|---|---|
| Published Mel-Roformer Crowd | 15.3 | Removes most laughs; voices under a laugh turn muddy |
| After 60 steps of fine-tuning | 21.0 | — |
| First run, round 15 | 21.9 | Clearly better; some lines spoken over a laugh still muddy |
| First run, round 26 | 22.0 | Not better than round 15 |
| Overlap run from round 15, first rounds | 22.1 | Fixed the worst line in our test clip |
| Overlap run, round 29 | 22.3 | Slightly better again; the one we use |

Past the first rounds the score moved by about a tenth of a dB a round, while differences by ear stayed clear.
[docs/notes.md](docs/notes.md) has the labeling thresholds, how to choose episodes and what each run did.

## Playing the track

Players that pick audio tracks freely play "No laughs" as it is, Apple TV and Plex's desktop apps among them.
Plex's app on Samsung TVs plays only a file's first audio track directly. Pick "No laughs" there and Plex converts
it to AAC as it plays, which works. That app lists the track by language and format, "English (AC3 Stereo)", not by
its name.

## Limits

- A loud laugh right on top of a line can still leave the voice muddy. The overlap run fixed most such lines in
  our tests, not all.
- A model is trained for one show; train a new one for each. So far laughlab has been tried on one show.
- Work on one show at a time. The volume names everything by `SxxEyy` alone, so a second show's episodes would mix
  with the first's.
- The track is stereo. A 5.1 episode keeps its 5.1 track and gains a stereo "No laughs" one.
- Only an episode's first audio track is cleaned. An episode whose first track is commentary or another language
  needs a file with the main track first.
- Episodes go to your Modal account's volume and stay there until you delete them. Keep your training audio, and
  any checkpoint trained on it, to yourself: the episodes are someone else's work.

## Tests

```bash
python3 tests/test_spans.py && python3 tests/test_mux.py
```

`test_spans.py` checks which moments become training audio and needs numpy. `test_mux.py` builds small episodes
with ffmpeg and adds tracks to them; it skips itself without ffmpeg and mkvmerge. Neither touches Modal.

## Credits

- **Mel-Roformer Crowd**, by aufr33 and viperx: the model laughlab starts from. laughlab downloads it from
  [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator)'s release page and checks its
  SHA-256. We found no license published with it.
- **[Music-Source-Separation-Training](https://github.com/ZFTurbo/Music-Source-Separation-Training)**, by Roman
  Solovyev (ZFTurbo), MIT: labeling, training and inference. The Modal image clones a pinned commit.

## License

MIT. See [LICENSE](LICENSE).
