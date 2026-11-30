#!/usr/bin/env python3
"""
Find and repair whisper repeat loops in transcript.json (a list of {start, end, text}).

A repeat loop is whisper writing the same line on consecutive segments over a quiet
stretch, sometimes for many segments in a row.

List loops (exit 1 if any are found):
    loop_check.py CACHE_DIR/transcript.json [--min 4]

Replace one loop window with a re-run of just that window (see helpers/whisper-engine.md):
    loop_check.py CACHE_DIR/transcript.json --replace START END [RERUN.json]

--replace keeps a before-copy (transcript.before-loopfix-<START>.json, never overwritten),
removes every segment that starts inside [START, END), inserts the re-run's segments
(whisper-cli JSON, times shifted by START) minus any line that is still the loop line or
repeats back to back, then rewrites transcript.json and transcript.txt.
With no RERUN.json the loop is simply dropped.
"""

import argparse
import json
import os
import re
import shutil
import sys


def norm(text):
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


def find_loops(segments, min_run):
    loops, i = [], 0
    while i < len(segments):
        key = norm(segments[i]["text"])
        j = i + 1
        while j < len(segments) and key and norm(segments[j]["text"]) == key:
            j += 1
        if key and j - i >= min_run:
            loops.append({"start": segments[i]["start"], "end": segments[j - 1]["end"],
                          "count": j - i, "text": segments[i]["text"]})
        i = j
    return loops


def ts(sec):
    sec = int(sec)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def write_txt(segments, path):
    with open(path, "w", encoding="utf-8") as fh:
        for s in segments:
            fh.write(f"[{ts(s['start'])}] {s['text']}\n")


def load_rerun(path, offset):
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    if isinstance(raw, list):  # already normalized
        segs = raw
    else:  # whisper-cli -oj
        segs = [{"start": r["offsets"]["from"] / 1000.0, "end": r["offsets"]["to"] / 1000.0,
                 "text": r["text"].strip()} for r in raw.get("transcription", [])]
    return [{"start": s["start"] + offset, "end": s["end"] + offset, "text": s["text"]} for s in segs]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("transcript")
    ap.add_argument("--min", type=int, default=4, help="identical consecutive segments that count as a loop")
    ap.add_argument("--replace", nargs="+", metavar=("START END", "RERUN"),
                    help="START END in seconds, then optional re-run JSON")
    a = ap.parse_args()

    with open(a.transcript, encoding="utf-8") as fh:
        segments = json.load(fh)

    if not a.replace:
        loops = find_loops(segments, a.min)
        for lp in loops:
            print(f"LOOP {ts(lp['start'])}-{ts(lp['end'])} ({lp['start']:.1f}s to {lp['end']:.1f}s), "
                  f"{lp['count']}x: {lp['text'][:80]}")
        if not loops:
            print("No repeat loops found.")
        sys.exit(1 if loops else 0)

    if len(a.replace) not in (2, 3):
        ap.error("--replace takes START END [RERUN.json]")
    start, end = float(a.replace[0]), float(a.replace[1])
    loop_keys = {norm(lp["text"]) for lp in find_loops([s for s in segments if start <= s["start"] < end], 2)}

    folder = os.path.dirname(os.path.abspath(a.transcript))
    backup = os.path.join(folder, f"transcript.before-loopfix-{int(start)}.json")
    if not os.path.exists(backup):
        shutil.copy2(a.transcript, backup)

    kept = [s for s in segments if not (start <= s["start"] < end)]
    added = []
    if len(a.replace) == 3:
        prev = None
        for s in load_rerun(a.replace[2], start):
            k = norm(s["text"])
            if not k or k in loop_keys or k == prev:
                continue
            added.append(s)
            prev = k
    merged = sorted(kept + added, key=lambda s: s["start"])

    with open(a.transcript, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, ensure_ascii=False, indent=2)
    write_txt(merged, os.path.join(folder, "transcript.txt"))
    print(f"Removed {len(segments) - len(kept)} segments in {ts(start)}-{ts(end)}, "
          f"inserted {len(added)} from the re-run. Before-copy: {backup}")


if __name__ == "__main__":
    main()
