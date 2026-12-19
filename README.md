# laughlab: remove the laugh track from sitcoms

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

laughlab removes the studio audience laughter from sitcom episodes. It adds a second audio track, "No laughs", to each episode file. Pick that track in Plex, Jellyfin or any player with an audio menu, and the show plays without its laugh track. The original audio stays untouched and stays the default.

Most laugh track removers detect the laughs and mute them. That also mutes every line spoken over a laugh, and sitcoms are full of those. laughlab splits the laughter from the voices with an AI source-separation model. It first fine-tunes that model on your show, so the dialogue under a laugh comes through clearly.

We built it on the first eight seasons of *Two and a Half Men*, 177 episodes. Fine-tuning raised the model's score on held-out test mixes from 15.3 to 22.3 dB. The whole project, training included, cost about $45 in cloud GPU time.

## What you need

- Python 3.11 or newer.
- [ffmpeg](https://ffmpeg.org) and mkvmerge from [MKVToolNix](https://mkvtoolnix.download), on your PATH. On a Mac: `brew install ffmpeg mkvtoolnix`.
- A [Modal](https://modal.com) account. The GPU work runs there, billed by the second. Training a show's model costs about $25, and cleaning a few cents an episode.
- The show as `.mkv` files with `SxxEyy` in their names, as Plex and Jellyfin name them.

You don't need a GPU. Your machine only reads the episodes and writes the new track into them.

## Install

```bash
git clone https://github.com/JamMaster1999/laughlab
cd laughlab
pip install .
modal setup
```

`modal setup` signs you in to Modal through your browser.

## Quick start

1. **Upload** the audio of every episode you'll use. laughlab copies only each file's first audio track, as it is.

   ```bash
   laughlab upload ~/TV/Show/Season\ 0*/*.mkv
   ```

2. **Label.** Pick about three training episodes a season, from across the show's whole run. Add two more to test against. laughlab cuts stretches of pure laughter and pure talking from them to train on.

   ```bash
   modal run -m laughlab.cloud::label --train S01E03,S01E11,S01E18,S02E03,S02E11,S02E18 --valid S01E07,S02E06
   ```

   ```
   {'episode': 'S01E03', 'split': 'train', 'seconds': 1290, 'laugh_s': 148, 'other_s': 520}
   ...
   validation mixes made
   ```

3. **Train.** A run takes about three hours on an H100. `--detach` keeps it going after you close the terminal.

   ```bash
   modal run --detach -m laughlab.cloud::train --run ft1
   ```

4. **Listen.** Choose a minute where laughs land on lines, and compare it before and after.

   ```bash
   modal run -m laughlab.cloud::listen --checkpoint ft1 --episode S02E05 --start 4:30
   ```

   ```
   wrote S02E05-4m30-original.flac
   wrote S02E05-4m30-ft1.flac
   ```

5. **Train on the overlaps.** A second run starts from the first and trains only on laughs over lines. It usually sounds better again.

   ```bash
   modal run --detach -m laughlab.cloud::train --run ft2 --start-from ft1 --focus-overlaps
   ```

6. **Clean and add the track.**

   ```bash
   modal run -m laughlab.cloud::clean --checkpoint ft2 --episodes S01E01,S01E02,S01E03
   laughlab add-track ~/TV/Show/Season\ 01/*S01E0[1-3]*.mkv
   ```

Scan the library in Plex, or choose "Analyze" on an episode, and "No laughs" appears in its audio menu. [The guide](docs/guide.md) covers each step in depth: choosing episodes, labeling thresholds, training options, costs and cleanup.

## How it works

The published [Mel-Roformer Crowd](#credits) model already removes most laughter. It struggles when a laugh lands on a line. It takes part of the voice along with the laugh, and the line sounds muddy. laughlab fine-tunes the model on your show to fix that.

First, the published model runs over your training episodes. laughlab keeps only the clear-cut moments: laughter with nobody talking, and talking with no laughter. It cuts these from the original audio. Training mixes them at random volumes, which creates overlaps with a known right answer. You pick the final checkpoint by ear. After the first few rounds, the score barely moves while the sound still changes.

[How it works](docs/how-it-works.md) explains this in more detail, with the results on our example show.

## What leaves your machine

| What | Where it goes | How long it stays |
|---|---|---|
| Each episode's first audio track | Your own Modal volume | Until you delete it |
| Training audio, checkpoints, cleaned tracks | The same volume | Until you delete it |
| Video, subtitles, other audio tracks | Nowhere | |

Keep the training audio, and any model trained on it, to yourself. The episodes are someone else's work.

## Limits

- A very loud laugh on top of a line can still leave the voice a little muddy. The overlap run fixed most of those lines in our tests, but not all.
- A model learns one show. Train a new one for each show. So far laughlab has been used on one show.
- The new track is stereo. A 5.1 episode keeps its 5.1 track and gains a stereo "No laughs" track.
- laughlab cleans each file's first audio track. That track should be the main mix, not a commentary.
- Episode files must be Matroska (`.mkv`).
- Work on one show at a time. The Modal volume names everything by `SxxEyy` alone.

## FAQ

**Does it change my files?** It rewrites each episode with one more audio track. Nothing is re-encoded. laughlab checks each rewritten copy before it replaces the original.

**Which players can play the track?** Any player that lets you switch audio tracks, such as Plex, Jellyfin, Infuse or VLC. Plex's app on Samsung TVs converts the track as it plays, which works fine. See [troubleshooting](docs/troubleshooting.md#a-samsung-tv-converts-the-track-or-plays-no-sound).

**Can I use my own GPU?** Not without changing the code, which is written for Modal. A CPU is far too slow: it took about 30 minutes for one minute of audio.

**Why does `add-track` refuse some episodes?** A track has to match its episode's audio to a tenth of a second, or it drifts out of sync. A different release of the episode, or a damaged file, fails that check. See [troubleshooting](docs/troubleshooting.md#add-track-refuses-an-episode).

## Documentation

- [How it works](docs/how-it-works.md): why each show needs its own model, and the results on our example show.
- [Step-by-step guide](docs/guide.md): choosing episodes, labeling thresholds, training, costs and cleanup.
- [Troubleshooting](docs/troubleshooting.md): refused episodes, stalls, missing tracks and Samsung TVs.

## Tests

```bash
python3 tests/test_spans.py && python3 tests/test_mux.py
```

`test_spans.py` needs numpy. `test_mux.py` builds small test episodes and needs ffmpeg and mkvmerge. Neither touches Modal.

## Credits

- **Mel-Roformer Crowd**, by aufr33 and viperx, is the model laughlab starts from. laughlab downloads it from [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator)'s release page and checks its SHA-256. We found no license published with it.
- **[Music-Source-Separation-Training](https://github.com/ZFTurbo/Music-Source-Separation-Training)**, by Roman Solovyev (ZFTurbo), MIT, does the labeling, training and cleaning. laughlab pins one commit of it.

## License

MIT. See [LICENSE](LICENSE).
