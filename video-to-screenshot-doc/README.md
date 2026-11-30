# video-to-screenshot-doc

A client call ends. An hour of video, and somewhere in it are the few minutes that matter: the screens they
showed, the fixes they asked for, the thing they said about pricing.

Now someone has to find them. Scrub the timeline, pause, screenshot, type out what was said, paste it next to
the picture. Then do it again for the next moment.

I don't have time for this. It breaks my flow.

So I tell Claude what I'm after, in plain words: "everything they say about UI fixes". It listens to the call,
finds those moments, grabs a clean still of the screen at each one, and puts it in a Word document with the
words spoken around it. Ready to hand to an editor, or to keep as the notes I never took.

<img src="images/demo-run-page.png" width="560" alt="One page of a Word document made by video-to-screenshot-doc: a title, a screenshot of a shared web page at 00:56, and the spoken words from that moment underneath">

*A real test run of video-to-screenshot-doc on a demo call. One page of the Word document it made.*

The demo call is made up. It is two computer voices (macOS `say`) talking over public pages from this repository. No real person or client is in it.

## What it does

You type `/video-to-screenshot-doc`, give it a recording and say what to pull out ("everything they say about how to install the tools"). Then:

- **It transcribes the audio on your computer.** If the recording has more than one audio track (your mic and the call, for example), it mixes them all, so both sides of the call are in the text.
- **It finds the moments that match your prompt.** It reads the transcript and picks the stretches where that topic is talked about.
- **It grabs a still of what was on screen** at each of those moments.
- **It builds a Word document (.docx)** next to the video: each still sits beside the words spoken around it.
- **It tells you what it did and what it was unsure about.** For example a screen it may have missed.

For a recording of your whole screen (a call recorded with a screen recorder), it can also crop each still down to the shared screen, so your other windows stay out of the document. That is Step 4b. Read [Step 4b: what was tested](#step-4b-cropping-a-shared-screen-what-was-tested-and-what-was-not) first.

## Before you start: what to install

Everything below is free except Claude Code.

| Need | Why | Free or paid? |
|---|---|---|
| [Claude Code](https://code.claude.com/docs/en/overview) | The skill runs there, and Claude does the finding and the writing | **Paid:** a Claude subscription (Pro or higher) or an Anthropic Console account. Not in the Free plan. Each run uses your plan's limits or credits. Prices: [claude.com/pricing](https://claude.com/pricing) |
| [ffmpeg](https://ffmpeg.org) (includes `ffprobe`) | Reads the video, mixes the audio, grabs the stills | Free, open source |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (the `whisper-cli` program) | Turns the audio into text, on your computer | Free, open source |
| A Whisper model file (`ggml-*.bin`) that **you** download | The speech model whisper.cpp uses | Free. `ggml-large-v3-turbo.bin` is about 1.6 GB |
| Python 3 | The skill's scripts. It makes its own small virtual environment (venv) for them | Free |
| Four Python packages: `python-docx`, `Pillow`, `NumPy`, `SciPy` | Build the Word file, handle images, find the share on screen | Free. The first run installs them into the skill's own venv, and pip also installs what they depend on (for example `lxml` and `typing_extensions` for `python-docx`, per its PyPI data) |

**Which computer.** Written for and tested on a Mac. The one Mac-only part is `-hwaccel videotoolbox`, which uses Apple's VideoToolbox to decode video faster in one step. The skill turns it on only when the system is macOS and leaves it empty elsewhere. Linux and Windows are not tested.

**Install whisper.cpp.** On a Mac, or on Linux with [Homebrew](https://brew.sh):

```bash
brew install whisper.cpp
```

Or build it yourself from [github.com/ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp); its page lists the steps (`cmake`). Either way you need the `whisper-cli` program, and a check shows it: `command -v whisper-cli`. Homebrew installs ffmpeg the same way: `brew install ffmpeg`.

**The model.** The skill never downloads a model for you. You pick one from the whisper.cpp model page, [huggingface.co/ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp), and download it yourself. I use `ggml-large-v3-turbo.bin`, about 1.6 GB. A smaller, rougher option is `ggml-base.bin`, about 150 MB. Sizes are as listed on that page on the day I checked. Each file's page on Hugging Face also shows its SHA256 checksum: after the download, run `shasum -a 256 <the file>` and compare the two.

## How to install

Copy the inner skill folder into your skills folder, by hand. Run this from the `video-to-screenshot-doc` folder of this repository:

```bash
mkdir -p ~/.claude/skills && cp -R skill/video-to-screenshot-doc ~/.claude/skills/
```

Already have a copy? This replaces its files. Keep your own edits somewhere else first.

Then tell the skill where your model is, once. Put the full path of the `.bin` file in this settings file (change the path to yours):

```bash
mkdir -p ~/.config/video-to-screenshot-doc
printf '%s\n' '/full/path/to/ggml-large-v3-turbo.bin' > ~/.config/video-to-screenshot-doc/whisper-model
```

Keep the path in single quotes, as shown. A single quote inside the path is written `'\''`. That file holds one line: the path. Nothing else is stored there. If it is missing, the skill stops and tells you what to do. It does not search your disk and does not download anything.

Start a new chat and type `/video-to-screenshot-doc /path/to/recording.mp4 everything they say about pricing`. The first run tells you before it installs the four Python packages.

## Step 4b: cropping a shared screen, what was tested and what was not

Step 4b is for a recording of your **whole screen** while you were on a call. Without it, your other windows could end up in the document. With a recording of only the shared screen or one window, the skill skips it.

- **Zoom, you share your screen:** `crop_share.py` finds the shared screen and crops to it. It also looks for Zoom's strip of camera tiles floating over the share and cuts it off, so faces stay out.
  - **Tested** on real Zoom recordings, with the strip on the left, standing up, in speaker layout: the strip was cut where it was there, a photo on a shared web page was left alone, no plain page was flagged.
  - **Not tested:** a strip on the right, a horizontal strip, gallery layout. For those, look at the crops yourself.
- **Google Meet, you share your entire screen:** there is no rectangle for the script to find, so the skill describes a hand method: a crop box per still. The box always cuts out the browser sidebar or tab list (and the menu bar, browser chrome and Dock or taskbar). It cuts out Meet's floating picture-in-picture window where it can, and greys that window out only where a crop would cut the content. No script checks it.
- **A still where no share is found** is marked `NEEDS OVERRIDE` and gets no crop. The script never falls back to the whole screen.
- **A still where camera tiles may be inside the box** (weak evidence of Zoom's strip) is marked `NEEDS LOOK` and gets no crop either. Claude looks at it and crops by hand or drops it.
- **The demo run did not use Step 4b.** The demo recording shows a browser window only, which the skill allows to skip.

**Known limits of the automatic crop:**

- A dark shared window next to a bright private window can make it crop the private window. It picks the largest bright, roughly landscape rectangle.
- One small camera tile (under about a quarter of the height) or a camera-off name tile is not cut and not flagged.
- A notification or banner sitting inside the shared screen stays in the crop.
- Google Meet has no script at all: it is a hand method.

The skill does not stop and wait for you: it builds the document after it has looked at the two contact sheets the script writes. **Look at the crops yourself before you share the document.**

## What it writes, and where

- **The Word document:** `<video-name>_frames.docx`, in the same folder as your video (unless you ask for somewhere else). It never overwrites a document: a rerun on the same video writes `<video-name>_frames-2.docx`, then `-3`, and says which.
- **A cache folder:** `.video-cache/<video-name>/`, beside the video. It holds the transcript, the stills, the document spec and the cropped stills. A second run on the same video, with a different prompt, reuses the transcript.
- **Throwaway files** are moved, never deleted:
  - Survey and sample thumbnails, the mixed audio file and the language-probe and loop-fix snippets go into `.video-cache/<video-name>/_old/` with a date in the name.
  - On a rerun, an old cropped still that no longer gets a crop (skipped, or marked `NEEDS OVERRIDE` or `NEEDS LOOK`) goes into `.video-cache/<video-name>/stills_cropped/_old/` (with a `-2` style name if that name is taken). A still that is cropped again simply overwrites its earlier crop in the cache, which can always be made again from the original still.
  - A loop fix keeps a backup of the transcript, `transcript.before-loopfix-<second>.json`, in the cache folder.
  - Empty those folders, or the whole `.video-cache/` folder, when you are done.
- **Files rewritten inside the cache folder:** grabbing a still again overwrites that still in `stills/`, and a loop fix rewrites `transcript.json` and `transcript.txt` (after saving the backup above). Nothing outside the cache folder is changed, apart from the Word document, the settings file and the venv.
- **What the Word document shows at the top:** its title (written from your capture prompt, not from the file name), the duration, your capture prompt and the frame count. The video's file name is **left out unless you ask for it**, because the document may be shared. No folder path from your computer is ever written into it.
- **Settings and tools:** `~/.config/video-to-screenshot-doc/whisper-model` (the path above) and the Python venv in `~/.local/share/video-to-screenshot-doc/venv`.

**What leaves your computer.** The audio is transcribed on your computer and the scripts upload nothing. But Claude reads the transcript text and looks at the stills to do the job, so that text and those pictures go to Claude, like anything else you put into a chat. On a whole-screen recording that includes the **uncropped** stills Claude looks at while it surveys the video and picks frames, before any crop: your other windows are in what Claude sees, even though they stay out of the document. Do not use it on a recording you are not allowed to share with Claude.

**What it costs.** One real run of the demo call (158 seconds) took about a minute and cost about USD 0.33 in Claude usage (Claude Sonnet, medium effort). A long call costs more; I have not measured that for this version.

## Uninstall

1. Delete the skill folder: `~/.claude/skills/video-to-screenshot-doc/`
2. Delete the model-path setting: `~/.config/video-to-screenshot-doc/`
3. Delete the Python venv the skill made: `~/.local/share/video-to-screenshot-doc/`
4. Delete each `.video-cache/` folder beside your videos (or just its `<video-name>/` folders), when you no longer need reruns. Your Word documents stay where they are.
5. Quit and reopen Claude Code.

ffmpeg, whisper.cpp and the model file are things you installed yourself. Remove them the way you installed them: for example `brew uninstall whisper.cpp`, and delete the `.bin` file you downloaded.

## Credits

**Inspired by**
- [claude-watch](https://github.com/taoufik123-collab/claude-watch) by taoufik123-collab (MIT), a skill that lets Claude analyze a video from scene-change frames and a transcript. Two ideas came from reading its page: grab a frame when the picture changes, and shrink the survey frames to 512 pixels. No code was copied. Both use standard ffmpeg features, written again in my own words.

**Built on**
- Nothing copied: the skill and its scripts are my own work.

**Uses**
- [Claude Code](https://code.claude.com/docs/en/overview) skills, by Anthropic.
- [ffmpeg](https://ffmpeg.org): LGPL 2.1 or later; some optional parts are GPL, and the Homebrew build is GPL-3.0-or-later ([ffmpeg.org/legal.html](https://ffmpeg.org/legal.html)). You install it yourself; nothing of it is in this repository.
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp): MIT.
- The [Whisper](https://github.com/openai/whisper) speech model, by OpenAI: MIT (code and model weights). You download the model file yourself.
- [python-docx](https://pypi.org/project/python-docx/): MIT.
- [Pillow](https://pypi.org/project/pillow/): MIT-CMU.
- [NumPy](https://pypi.org/project/numpy/): BSD-3-Clause (the package page lists a few more permissive licences for parts of it).
- [SciPy](https://pypi.org/project/scipy/): BSD.
- Licences are as each page showed them when I checked; none of these programs or packages is copied into this repository.

**The picture**
- The page in the picture is the real output of the demo run, turned into an image with [LibreOffice](https://www.libreoffice.org).

## Licence

MIT. See `LICENSE` at the top of this repository.

## What changed

- **1.0 (2026-11-30):** first public version.
