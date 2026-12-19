# Notes

What the README leaves out: why a show needs its own model, how the training audio is chosen, how to run the
training, and what it takes to get the track to play. The numbers come from our worked example, the first eight
seasons of *Two and a Half Men*. Read the README first.

## Why a show needs its own model

A multi-camera sitcom is taped in front of a studio audience, and the laughter is mixed into the same channels as
the dialogue. No edition carries it on a track of its own. In 5.1 mixes it can sit in the center channel with the
voices, as it does in our example, so keeping or dropping channels does not help either.

The published crowd model finds laughs well from the start. What it gets wrong are voices under a laugh: it takes
part of the voice with the laughter, and the line comes out muddy. Fine-tuning on the show fixes most of that.

## Labeling

`laughlab/spans.py` sorts every tenth of a second of an episode into crowd, dialogue or neither, from the
published model's two stems. Its thresholds sit at the top of the file:

- **Crowd:** the crowd stem is at least -12 dB against the episode's average level, and 18 dB above everything
  else.
- **Dialogue:** the crowd stem is below -32 dB, or everything else is 30 dB above it.
- A crowd moment lasts at least half a second, a dialogue moment a second. A tenth of a second is trimmed from both
  ends, where stems bleed, and the edges fade over 20 ms.

The levels count from each episode's average because mixes vary across a show's run. In our example, the 5.1
seasons, downmixed, sat about 8 dB below the stereo ones, and fixed levels missed many of their laughs.

A 22-minute episode gives a few minutes of crowd and around ten of dialogue. The rest is overlaps and moments the
stems disagree on.

## Choosing episodes

- **Training:** spread episodes over the whole run of the show, since the sound changes between seasons. Three
  episodes a season worked for us: 24 in all.
- **Validation:** two held-out episodes from different eras. `label` builds twelve 30-second mixes from them, each
  of crowd from one and dialogue from one, with a fixed random seed.
- **Listening tests:** pick a minute or two where laughs land on lines, and keep those episodes out of both lists.
  Those lines decide which checkpoint to use.

## Training

Both runs in our example used batches of 4, 500 batches a round and 30 rounds, at a learning rate of 1e-5, the
published checkpoint's own final rate. Loudness augmentation scales each stem between half and one and a half.

**First run**, from the published model, which scored 15.3 on our validation mixes. Sixty steps of fine-tuning
already reached 21.0. The run then crept up: 21.9 at round 15, 22.0 at round 26. By ear, round 15 was the best;
later rounds scored higher and sounded no better. The hardest lines in our test minutes were still muddy.

**Overlap run** (`--focus-overlaps`), from the first run's best round. Two changes:

- Every training example holds some laughter (`min_mean_abs` 0.001). The first run also trained on stretches
  with no laugh at all, which it already handled.
- A laugh may be up to 2.25 times as loud as before against a voice at half, 13 dB above it. That is the case the
  first run leaves muddy.

The worst line in our test minutes came out clear within ten rounds. Scores rose from 21.6 in the first round to
22.3. Round 23 sounded good enough; round 29, the best-scoring, sounded slightly better again. One line improved
less than the rest.

The score is a poor guide past the first rounds. Most of each validation mix is easy, and an overlap is a few
seconds of it. Pick checkpoints by ear on the overlaps.

## GPUs

| GPU | Training | Cost per 1,000 steps |
|---|---|---|
| H100 | 1.87 steps a second | $0.64 |
| RTX PRO 6000 | 1.15 steps a second | $0.82 |

The H100 is faster and cheaper per step, so it trains. For one-off work the RTX PRO 6000 is cheaper: it removes
the laughs from a minute of audio in about two seconds. A CPU took about 30 minutes for the same minute, which
rules out doing this without a GPU.

Labeling and cleaning both run through the training code's own inference in full precision, about 5 to 6.5¢ an
episode, much of it starting the container and loading the model.

## Getting the track to play

**The format.** The track is AC3 stereo at 48 kHz and 224 kb/s. AC3 plays everywhere without conversion.

**Interleaving.** Matroska stores audio and video in turns, a few seconds of each, so a player reading the file
in order has both at hand. Our first tracks were written by ffmpeg with `-c copy` and no other options. On
episodes that carry a cover image, ffmpeg gave up interleaving and wrote the whole new track after the video: the
audio for minute six sat 1.5 GB past the video for minute six. Every player stalled on it. Plex's conversion for
a Samsung TV ran at speed 0, and an Apple TV buffered for over a minute after a pause or a track switch.
`-max_interleave_delta 0` made ffmpeg wait for every stream before it wrote, but then it held more than the
whole episode in memory: 2.6 GB for a 2.2 GB episode. Sparse subtitle tracks caused the same trouble as cover
images. laughlab now writes the file with mkvmerge, which interleaves on its own and held 0.7 GB for that episode.
`tests/test_mux.py` checks the result for both cases. For a while we blamed the Samsung app for those stalls; it
was the file.

**Start time.** Some files start their audio a little after the picture: a quarter of our example's first season
starts it at 0.083 s. Cleaning decodes the audio and loses that offset, so `add-track` starts the new track where
the episode's first audio track starts.

**Audio that ends early.** Some files stop their audio seconds before the picture ends. The length check compares
a track with where the audio really ends, not with the file, so these still take their track.

**Damaged files.** One of our files had 17 stretches of zeroed-out data, and the audio taken from it came out 12 s
short. Its track would have slipped further out of sync after each one; the length check refused it. Replace such a
file before cleaning it. `ffmpeg -v error -i EPISODE.mkv -map 0:a:0 -c copy -f null -` reports the damage.

**Track choice on a Samsung TV.** Plex's Samsung app plays only a file's first audio track directly. Its log says
"selected audio stream is not the first audio stream and direct play stream selection is not enabled". For any
other track, Plex copies the video and converts the audio to AAC as it plays. With the track interleaved, that
works. Turning on "Force Direct Play" in the app does not help: the player reports that it does not support
selecting an alternative audio stream, and plays no sound.
