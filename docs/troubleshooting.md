# Troubleshooting

- [`add-track` refuses an episode](#add-track-refuses-an-episode)
- [A step says an episode isn't uploaded or cleaned yet](#a-step-says-an-episode-isnt-uploaded-or-cleaned-yet)
- [Playback stalls or buffers on the "No laughs" track](#playback-stalls-or-buffers-on-the-no-laughs-track)
- [The track doesn't show up in Plex](#the-track-doesnt-show-up-in-plex)
- [A Samsung TV converts the track, or plays no sound](#a-samsung-tv-converts-the-track-or-plays-no-sound)
- [`add-track` uses a lot of memory](#add-track-uses-a-lot-of-memory)

## `add-track` refuses an episode

```
Show - S02E09.mkv: its audio lasts 1318.91 s and the track 1306.90 s; the track was made from another release, or from audio with gaps
```

Each cleaned track must match the length of its episode's audio to a tenth of a second. A shorter track would fall out of sync, so `add-track` stops before it changes any file. There are two usual causes.

**The file changed after you uploaded it.** Two releases of the same episode can differ by a few seconds. Upload and clean the episode again.

**The file is damaged.** A file with missing pieces can hold stretches of zeroed-out data. The audio taken from it then comes out short. This command shows the damage:

```bash
ffmpeg -v error -i "Show - S02E09.mkv" -map 0:a:0 -c copy -f null -
```

Lines like `0x00 at pos ... invalid as first byte of an EBML number` mean the file has holes. The episode probably glitches on its original track too. Replace the file, then upload, clean and add the track again.

Some files stop their audio a few seconds before the picture ends. Those pass, because laughlab measures where the audio really ends.

## A step says an episode isn't uploaded or cleaned yet

```
not uploaded yet: audio/S01E07.mka; run `laughlab upload` on their files first
not cleaned yet: clean/S01E04.ac3; run the clean step for them first
```

`label`, `listen` and `clean` check the volume before they start a GPU. `add-track` checks for cleaned tracks before it touches a file. Run the missing step for the episodes named, or leave them out of the command.

## Playback stalls or buffers on the "No laughs" track

A Matroska file stores audio and video in alternating chunks, so a player reading it in order has both at hand. When a track sits after all the video instead, the player has to jump across the whole file. Playback stalls, or takes a minute to resume after a pause.

laughlab writes files with mkvmerge, which interleaves every track, and its tests check this. If you added a track another way, find where the track's data starts:

```bash
ffprobe -v error -select_streams a:1 -show_entries packet=pos -of csv=p=0 "Show - S01E01.mkv" | head -1
```

A number close to the file's size means the track sits at the end. Run `add-track` on the file to rewrite it properly.

ffmpeg's defaults cause this on episodes with a cover image or a sparse subtitle track. ffmpeg then writes the whole new track after the video.

## The track doesn't show up in Plex

Plex notices changed files on its next library scan. To show the track right away, open the episode and choose "Analyze". If it still doesn't appear, check that the file has the track:

```bash
mkvmerge -J "Show - S01E01.mkv" | grep -o '"track_name": "[^"]*"'
```

## A Samsung TV converts the track, or plays no sound

Plex's app on Samsung TVs plays only a file's first audio track directly. Pick "No laughs" there, and Plex copies the video and converts the audio to AAC as it plays. That works, as long as the track is interleaved. The app lists the track by language and format, as "English (AC3 Stereo)", rather than by its name.

"Force Direct Play" in the app doesn't help. The player reports that it can't select another audio stream, and plays no sound. Apple TV and Plex's desktop apps play the track directly.

## `add-track` uses a lot of memory

mkvmerge usually needs little memory. Files that store a cover image as a video track are the exception. For one of our 2.2 GB episodes, mkvmerge used 0.7 GB.
