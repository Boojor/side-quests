# Whisper engine

How this skill transcribes: **one engine, on this computer:** `whisper-cli` (whisper.cpp)
with the model the user chose in `helpers/setup-check.md`, Check 2. Nothing is uploaded.
**Never download a model, never search the disk for one, never switch to Python
`whisper`.**

```bash
WHISPER=$(command -v whisper-cli)
MODEL=$(cat "$HOME/.config/video-to-screenshot-doc/whisper-model" 2>/dev/null)
[ -n "$WHISPER" ] && [ -f "$MODEL" ] && echo "whisper ready" || echo "STOP: run helpers/setup-check.md, Check 2"
```

If either is missing, stop and tell the user which one. Do not download a replacement.

## Step 1: Route the language (detect before the full run)

The large models are multilingual, but pinning `-l` improves accuracy and stops whisper
guessing wrong on a quiet or mixed-language opening. **If the user already told you the
language** (for example "this call is in Spanish"), use it: `LNG=es`. Otherwise detect it
from a 60 s sample in the middle (intros, music and silence throw detection off). Sample
from the mixed `audio.wav` from SKILL.md Step 2, so both sides of the call are in it:

```bash
# DURATION is the video length in seconds (from ffprobe)
MID=$(awk -v d="$DURATION" 'BEGIN{s=(d/2)-30; if(s<0)s=0; printf "%d", s}')
ffmpeg -nostdin -loglevel error -y -ss "$MID" -t 60 -i "$CACHE_DIR/audio.wav" "$CACHE_DIR/lang_probe.wav"
DETECT=$("$WHISPER" -m "$MODEL" -f "$CACHE_DIR/lang_probe.wav" -dl -nt 2>&1)
LNG=$(echo "$DETECT" | grep -oE 'detected language: [a-z]{2}' | awk '{print $3}' | tail -1)
[ -z "$LNG" ] && LNG=auto
mkdir -p "$CACHE_DIR/_old" && mv "$CACHE_DIR/lang_probe.wav" "$CACHE_DIR/_old/lang_probe-$(date +%Y%m%d-%H%M%S).wav"
```

The variable is `LNG`, not `LANG`: `LANG` is the shell's own locale setting, and
overwriting it can change how other commands behave.

**Always print the detected language** so the user can override it: "Detected language:
Spanish (es), transcribing with `-l es`."

**Mixed-language calls.** whisper does not switch language per segment; it transcribes
the whole file as one language. Pin `-l` to the **dominant** language. If the probe is near
50/50 or the result reads wrong, probe another 60 s window, or transcribe twice (for
example `-l es` and `-l en`) and keep the one that reads correctly. Words from a second
language inside the main one often come out garbled: keep the raw output and add a
cleaned version.

## Step 2: Run whisper-cli

```bash
"$WHISPER" -m "$MODEL" -f "$CACHE_DIR/audio.wav" -l "$LNG" -oj -of "$CACHE_DIR/whisper_raw" \
           -t 8 --no-prints 2>&1 | tee "$CACHE_DIR/whisper.log"
```

- `-oj` writes `whisper_raw.json` with segment timestamps (needed to match text to frames)
- `-t 8` threads (lower it on a machine with fewer cores)
- `--no-prints` keeps the log to the transcript lines, which is also the crash backup
  (below)
- The full run keeps whisper's context on (no `-mc 0`): it reads better. Loops are caught
  after the run (Step 4) and only that window is re-run with `-mc 0`.

For calls over about 30 minutes, run it in the background with the log, so a kill does
not lose everything (see "Recovering a killed run"). Time the first minute first and tell
the user the estimate.

## Step 3: Normalize to transcript.json

The folder goes in as an argument (`sys.argv[1]`), never typed into the Python source, and
the heredoc marker is quoted (`'PYEOF'`) so the shell changes nothing inside it:

```bash
"$PY" -I - "$CACHE_DIR" <<'PYEOF'
import json, sys
CACHE_DIR = sys.argv[1]
raw = json.load(open(f"{CACHE_DIR}/whisper_raw.json", encoding="utf-8"))
segments = [{"start": s["offsets"]["from"] / 1000.0, "end": s["offsets"]["to"] / 1000.0,
             "text": s["text"].strip()} for s in raw.get("transcription", [])]
json.dump(segments, open(f"{CACHE_DIR}/transcript.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
with open(f"{CACHE_DIR}/transcript.txt", "w", encoding="utf-8") as f:
    for s in segments:
        t = int(s["start"]); h, m, sec = t // 3600, (t % 3600) // 60, t % 60
        f.write(f"[{h:02d}:{m:02d}:{sec:02d}] {s['text']}\n" if h else f"[{m:02d}:{sec:02d}] {s['text']}\n")
PYEOF
```

(`$PY` is the venv's Python, set in SKILL.md, Prerequisites.)

## Step 4: Repeat-loop check (every run)

On a quiet stretch whisper can write the same line over and over, sometimes for many
segments in a row. Check after every run:

```bash
PY="$HOME/.local/share/video-to-screenshot-doc/venv/bin/python"
S='/full/path/of/the/folder/SKILL.md/is/in/scripts'   # the scripts folder beside SKILL.md (SKILL.md, Prerequisites), no other copy
"$PY" "$S/loop_check.py" "$CACHE_DIR/transcript.json"
```

It prints each loop as `LOOP 12:05-12:20 (725.0s to 740.0s), 9x: <line>`, or "No repeat
loops found." Short real replies ("Yeah." four times) can show up too: read the line
before treating it as a loop.

For each real loop, re-run **just that window** with context off (`-mc 0`), then put the
re-run in place of the loop. Widen the window by a few seconds on each side:

```bash
START=722; END=743   # seconds, from the LOOP line, widened
ffmpeg -nostdin -loglevel error -y -ss "$START" -to "$END" -i "$CACHE_DIR/audio.wav" "$CACHE_DIR/loop_win.wav"
"$WHISPER" -m "$MODEL" -f "$CACHE_DIR/loop_win.wav" -l "$LNG" -mc 0 -oj -of "$CACHE_DIR/loop_win" --no-prints
grep '"text"' "$CACHE_DIR/loop_win.json"        # look: real speech, or the same line again?
"$PY" "$S/loop_check.py" "$CACHE_DIR/transcript.json" --replace "$START" "$END" "$CACHE_DIR/loop_win.json"
# the window files are throwaway: move them aside so the next loop starts clean
mkdir -p "$CACHE_DIR/_old" && T=$(date +%Y%m%d-%H%M%S) \
  && mv "$CACHE_DIR/loop_win.wav" "$CACHE_DIR/_old/loop_win-$T.wav" \
  && mv "$CACHE_DIR/loop_win.json" "$CACHE_DIR/_old/loop_win-$T.json"
```

`--replace` keeps a before-copy (`transcript.before-loopfix-<START>.json`), drops the loop
line and any line repeated back to back, keeps any real speech the re-run found, and
rewrites `transcript.json` and `transcript.txt`. If the re-run is the loop line again
(silence), leave out the JSON argument to drop the loop: `--replace START END`. Run the
check again until it prints no loops. Say in the report which windows were re-run or
dropped. A loop over a silent opening (whisper writing "Thank you" again and again) is
common: drop it.

## Recovering a killed run

A long background run can be killed before it writes the JSON. The log holds every
segment printed so far:

```bash
# the log path goes in as an argument, as in Step 3; this prints the recovered segments as JSON
"$PY" -I - "$CACHE_DIR/whisper.log" <<'PYEOF'
import json, re, sys
LOG_FILE = sys.argv[1]
pattern = re.compile(r'\[(\d+):(\d+):(\d+\.\d+) --> (\d+):(\d+):(\d+\.\d+)\]\s+(.*)')
segments = []
for line in open(LOG_FILE, encoding="utf-8"):
    m = pattern.match(line.strip())
    if m:
        h1, m1, s1, h2, m2, s2, txt = m.groups()
        segments.append({"start": int(h1)*3600 + int(m1)*60 + float(s1),
                         "end":   int(h2)*3600 + int(m2)*60 + float(s2),
                         "text":  txt.strip()})
print(json.dumps(segments, ensure_ascii=False, indent=2))
PYEOF
```

Then transcribe only the missing tail (`ffmpeg -ss <last_end>` on `audio.wav`), shift its
times by `<last_end>`, and append.

## Word-level timestamps

`whisper-cli -oj` gives segment-level timing, which is all this skill needs. Do not switch
to Python whisper for word timing.
