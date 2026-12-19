# How laughlab works

This page explains why laughlab trains a model for each show, and where its training data comes from. It ends with the results on our example show. You don't need it to use laughlab. It helps when you pick a checkpoint, or when a line still sounds muddy.

## Why a show needs its own model

A multi-camera sitcom is taped in front of a live audience. The laughter goes into the same audio channels as the actors' voices. No release carries it on a track of its own. Even a 5.1 mix can put the laughs in the center channel with the dialogue, so muting channels doesn't remove them.

Source-separation models can pull a crowd out of a mix. The published Mel-Roformer Crowd model removes most of a sitcom's laughs. It struggles when a laugh lands on a line, which in a sitcom happens constantly. The model can't tell where the laugh ends and the voice begins. It takes part of the voice along with the laugh, and the line comes out thin and muddy.

A model that has heard hundreds of this show's laughs, and this cast's voices, handles those moments much better. laughlab trains one without anyone marking a laugh by hand.

## Where the training data comes from

The published model is already reliable when only one thing happens at a time. laughlab runs it over the training episodes and keeps the clear-cut stretches:

- **Laughter alone:** the model hears a loud crowd and almost nothing else.
- **Talking alone:** the model hears people and no crowd at all.

laughlab throws away the stretches where laughter and talking overlap, since the model's answer there is the thing to improve. It cuts the kept stretches from the episode's original audio, so the model trains on the show's real sound. [The guide](guide.md#labeling) lists the exact thresholds.

Training mixes random stretches of laughter and talking at random volumes. Each mix is an overlap with a known right answer, which the episodes alone can't provide.

## Two training runs

The first run starts from the published model. It trains on everything the labeling kept, including talking with no laugh at all. The model learns the show's voices and learns to leave clean dialogue alone.

The second run, turned on with `--focus-overlaps`, starts from the first run's best checkpoint. Every example holds a laugh, and a laugh can be up to 13 dB louder than the voice under it. That is the case the first run still gets wrong.

Here are the scores on our example show, the first eight seasons of *Two and a Half Men*. The score is SDR in dB: how close the model's output comes to the known answer. Higher is better.

| Model | Score | How it sounded |
|---|---|---|
| Published Mel-Roformer Crowd | 15.3 | Most laughs gone; voices under a laugh muddy |
| First run, after 60 steps | 21.0 | |
| First run, round 15 | 21.9 | Clearly better; some lines over a laugh still muddy |
| First run, round 26 | 22.0 | No better than round 15 |
| Second run, early rounds | 22.1 | The worst line in our test minute came out clear |
| Second run, round 29 | 22.3 | A little better again; the one we kept |

## Why you pick the checkpoint by ear

After the first few rounds, the score rises by about a tenth of a dB a round. The sound keeps changing in ways the score doesn't follow. Each validation mix lasts 30 seconds, and the overlap that matters fills a second or two of it. Use the `listen` step to compare checkpoints on the same minute, and trust your ears.

## The track laughlab adds

The cleaned audio becomes a stereo AC3 track at 48 kHz and 224 kb/s. Every TV and soundbar plays AC3 without converting it. mkvmerge writes the track into the episode, interleaved with the video, so players read both together. The track starts at the same moment as the episode's own audio. The original track stays first and stays the default.
