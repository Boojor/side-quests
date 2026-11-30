# Setup Check

Run before anything else. All four must pass.

## Check 1: ffmpeg and ffprobe

```bash
ffmpeg -version 2>&1 | head -1
ffprobe -version 2>&1 | head -1
```

If either fails: "ffmpeg is required but not installed. Install it with `brew install ffmpeg`
(Mac, or Linux with Homebrew) or your system's package manager."
Some ffmpeg builds (Homebrew's, for one) have **no `drawtext` filter**. Never label frames
or sheets with ffmpeg; label them with PIL (as `scripts/crop_share.py` does).

## Check 2: whisper-cli and the user's speech model

The skill transcribes on this computer with whisper.cpp. The user installs it and picks
a model **once**; the skill remembers the model's path in a small settings file.

```bash
WHISPER=$(command -v whisper-cli)
CONF="$HOME/.config/video-to-screenshot-doc/whisper-model"
MODEL=""; [ -f "$CONF" ] && MODEL=$(cat "$CONF")
if [ -n "$WHISPER" ] && [ -f "$MODEL" ]; then echo "whisper ready: $WHISPER with $MODEL"
else echo "STOP: whisper-cli: ${WHISPER:-missing}; model: ${MODEL:-not set}"; fi
```

If it prints STOP, tell the user what is missing and stop:

- **whisper-cli missing:** install whisper.cpp with `brew install whisper.cpp` (Mac, or
  Linux with Homebrew), or build it from https://github.com/ggml-org/whisper.cpp .
- **Model not set:** the user downloads one model file (`ggml-<name>.bin`) themselves
  from whisper.cpp's model page, https://huggingface.co/ggerganov/whisper.cpp . A good
  default for most languages is `ggml-large-v3-turbo.bin` (about 1.6 GB); a smaller,
  rougher one is `ggml-base.bin`. Then ask them for the file's full path, and with their
  OK save it:

  ```bash
  mkdir -p "$HOME/.config/video-to-screenshot-doc"
  printf '%s\n' '/full/path/to/ggml-large-v3-turbo.bin' > "$HOME/.config/video-to-screenshot-doc/whisper-model"
  ```

**Never download a model yourself, never search the disk for one, and never switch to
Python `whisper`.** The user chooses what runs on their computer. Details:
`helpers/whisper-engine.md`.

## Check 3: the skill's Python venv

Many systems refuse `pip install` into the system Python (`externally-managed-environment`,
PEP 668). The skill keeps its own venv in a fixed tool folder, created once and reused.
The first run downloads four packages from PyPI (python-docx, Pillow, NumPy, SciPy) plus
their dependencies (for example lxml and typing_extensions for python-docx): say so
before running it.

```bash
V="$HOME/.local/share/video-to-screenshot-doc/venv"
[ -x "$V/bin/python" ] || python3 -m venv "$V"
"$V/bin/python" -c "import docx, PIL, numpy, scipy" 2>/dev/null \
  || "$V/bin/python" -m pip install -q --disable-pip-version-check python-docx pillow numpy scipy
"$V/bin/python" -c "import docx, PIL, numpy, scipy; print('venv ready')"
```

Run every script of this skill with `"$V/bin/python"`, never plain `python3`.

## Check 4: the video file

```bash
# VIDEO is the absolute path set once in single quotes (SKILL.md, Step 1)
ffprobe -v error -show_entries stream=index,codec_type,width,height,r_frame_rate,channels -of compact -protocol_whitelist file -i "$VIDEO"
```

If ffprobe errors: "Could not read the video file. The file may be corrupt or in an
unsupported format." (Say the path to the user in plain words; never paste it into a command.) Note from the output: **how many audio streams** (Step 2 mixes them
all), and the resolution and fps (a full laptop-display size such as 3456x2234 at 60 fps is
a whole-screen recording: the Step 3 survey and the Step 4b crop apply).
