#!/usr/bin/env python3
"""
Crop each still to the shared screen, for whole-screen recordings (e.g. CleanShot)
where the call's screen share is only one window among others.

Usage (run with the skill's venv python, it has Pillow, numpy and scipy):
    crop_share.py STILLS_DIR OUT_DIR [--overrides overrides.json] [--threshold 200] [--pad 0]

How it finds the share: shrink the still to 640 px wide, mark bright pixels
(grey >= threshold), close small gaps (text), fill enclosed holes, cut thin
bridges between windows, label the connected regions (scipy.ndimage.label) and
keep the largest one that is close to a rectangle and roughly landscape (width/height
0.9 to 2.6, so a half-hidden share or a side panel is not taken). That box, scaled back to full
size, is the crop. Zoom draws a dark frame around a share, so a light app shared
on the call comes out as one clean bright block.

Overrides (a JSON file, optional), one entry per still that the auto crop got wrong:
    {
      "frame_03.png": [x, y, w, h],     # crop box in full-size pixels
      "frame_07.png": "full",           # keep the whole still (only if nothing private shows)
      "frame_09.png": "skip"            # leave this still out (no crop written)
    }

Two more checks on every still (added after real Zoom recordings needed them):
  * Zoom video strip. When the recorder shares their own screen, Zoom floats a strip of
    participant camera tiles over the shared screen, inside the found box. Camera tiles
    are colourful, mid-tone "photo" cells; app UI is flat white or grey with dark text.
    A tall run of photo-like columns inside the box is the strip: the box is cut to the
    side of the strip away from the box's centre ("strip removed"). Weaker evidence, a
    horizontal strip, or a cut that would leave too little is "VIDEO STRIP? check": the still
    gets NO crop (it is listed as NEEDS LOOK, the script exits 2) until a person looks at it and
    gives a box by hand (an override box is the person's call and is written).
    Faces of participants never go into the doc.
  * Share bar. When the recorder shares, Zoom draws a green border round the whole screen
    (and a green "You are screen sharing" pill at the top). Each still is reported as
    sharing yes or no. A window on the recorder's screen without the border was NOT
    shared in the call, unless the still shows the Zoom window of someone else's share.

Writes:
    OUT_DIR/<same name>.png     the cropped stills (use THESE in doc_spec.json)
    OUT_DIR/crops.json          the box used for each still and how it was chosen
    OUT_DIR/contact_boxes.jpg   every original, small, with the crop box drawn in red
    OUT_DIR/contact_crops.jpg   every crop, small, labelled
A still where no rectangle was found is marked NEEDS OVERRIDE and gets no crop:
never fall back to the whole screen by default, it can show private windows. A crop left over
from an earlier run for a still that now has no crop is moved to OUT_DIR/_old/, never deleted.
"""

import argparse
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

WORK_WIDTH = 640
MIN_ASPECT, MAX_ASPECT = 0.9, 2.6  # a shared screen is roughly landscape
CELL = 8              # photo-cell size, in work pixels
STRIP_COL_MIN = 0.40  # share of the box's cell rows that are photo-like, per column: cut
STRIP_HINT_MIN = 0.25 # weaker evidence: flag, do not cut
STRIP_EDGE_MIN = 0.10 # once a strip is found, its edge columns down to this still belong to it
# Measured on real Zoom stills: the camera strip scored about 0.53, a photo on a shared web
# page about 0.30, app UI 0.12 or less. With lower limits (0.20 / 0.10) the photo was cut
# out of the share and a plain text page was flagged.


def is_green(a):
    """Zoom's share green: the border (about 129,184,35) and the pill (about 44,209,67)."""
    a = a.astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (g > 140) & (g - r > 40) & (g - b > 40)


def recorder_sharing(img):
    """True when Zoom's green border runs along at least 3 edges of the still."""
    a = np.asarray(img.convert("RGB"))
    edges = [a[:12], a[-12:], a[:, :12], a[:, -12:]]
    return bool(sum(is_green(e).mean() > 0.5 for e in edges) >= 3)


def photo_cells(img):
    """Boolean grid (rows x cols of CELL work px): colourful, mid-tone, textured cells."""
    s = WORK_WIDTH / img.width
    a = np.asarray(img.convert("RGB").resize((WORK_WIDTH, max(1, int(img.height * s))))).astype(float)
    lum, sat = a.mean(2), a.max(2) - a.min(2)
    hc, wc = lum.shape[0] // CELL, lum.shape[1] // CELL
    L = lum[:hc * CELL, :wc * CELL].reshape(hc, CELL, wc, CELL)
    S = sat[:hc * CELL, :wc * CELL].reshape(hc, CELL, wc, CELL)
    std = L.std(axis=(1, 3))
    mid = ((L > 40) & (L < 215)).mean(axis=(1, 3))
    return (std > 12) & (mid > 0.6) & (S.mean(axis=(1, 3)) > 12), s


def runs(mask, gap=1):
    """[(start, end_exclusive)] of True runs in a 1-D mask, bridging gaps up to `gap`."""
    out, start, last = [], None, None
    for i, v in enumerate(mask):
        if v:
            if start is None:
                start = i
            elif i - last > gap + 1:
                out.append((start, last + 1))
                start = i
            last = i
    if start is not None:
        out.append((start, last + 1))
    return out


def check_video_strip(img, box):
    """Return (box, status): status 'none', 'removed' (box cut) or 'check' (flag only)."""
    P, s = photo_cells(img)
    x, y, w, h = box
    c0, c1 = int(x * s) // CELL, int((x + w) * s) // CELL
    r0, r1 = int(y * s) // CELL, int((y + h) * s) // CELL
    sub = P[r0:r1, c0:c1]
    if sub.size == 0:
        return box, "none"
    col = sub.mean(0)
    row = sub.mean(1)
    strong = [(a, b) for a, b in runs(col >= STRIP_COL_MIN) if b - a >= 4]
    if strong:
        a, b = max(strong, key=lambda r: r[1] - r[0])
        n_cols = sub.shape[1]
        # The strict threshold finds the strip's core only; its edge columns hold fewer photo
        # cells. Widen to the soft edge, plus one cell, so no slice of a face is left in.
        while a > 0 and col[a - 1] >= STRIP_EDGE_MIN:
            a -= 1
        while b < n_cols and col[b] >= STRIP_EDGE_MIN:
            b += 1
        a, b = max(0, a - 1), min(n_cols, b + 1)
        if (b - a) <= 0.35 * n_cols:
            to_px = lambda c: int(round((c0 + c) * CELL / s))
            if (a + b) / 2 < n_cols / 2:   # strip in the left half: keep what is right of it
                nx = to_px(b)
                new = (nx, y, x + w - nx, h)
            else:                          # right half: keep what is left of it
                new = (x, y, to_px(a) - x, h)
            if new[2] >= 0.4 * w:
                return new, "removed"
        return box, "check"
    weak_cols = [(a, b) for a, b in runs(col >= STRIP_HINT_MIN) if b - a >= 4]
    weak_rows = [(a, b) for a, b in runs(row >= STRIP_COL_MIN) if b - a >= 4]
    if weak_cols or weak_rows:
        return box, "check"
    return box, "none"


def find_share_box(img, threshold):
    """Return ((x, y, w, h) in full-size px, fill ratio) or (None, 0)."""
    scale = WORK_WIDTH / img.width
    small = img.convert("L").resize((WORK_WIDTH, max(1, int(img.height * scale))))
    mask = np.asarray(small) >= threshold
    mask = ndimage.binary_closing(mask, structure=np.ones((3, 3)), iterations=2)
    mask = ndimage.binary_fill_holes(mask)
    mask = ndimage.binary_opening(mask, structure=np.ones((3, 3)), iterations=3)
    labels, n = ndimage.label(mask)
    if n == 0:
        return None, 0.0
    total = mask.shape[0] * mask.shape[1]
    best, best_area, best_fill = None, 0, 0.0
    for i, sl in enumerate(ndimage.find_objects(labels), start=1):
        if sl is None:
            continue
        h = sl[0].stop - sl[0].start
        w = sl[1].stop - sl[1].start
        area = w * h
        if area < 0.02 * total:
            continue
        fill = float((labels[sl] == i).sum()) / area
        if fill < 0.6:  # not a window-like rectangle
            continue
        if not (MIN_ASPECT <= w / h <= MAX_ASPECT):  # a sliver: the share is half hidden, or a side panel
            continue
        if area > best_area:
            best, best_area, best_fill = (sl[1].start, sl[0].start, w, h), area, fill
    if best is None:
        return None, 0.0
    x, y, w, h = best
    return (int(x / scale), int(y / scale), int(round(w / scale)), int(round(h / scale))), best_fill


def clamp_box(box, img, pad):
    x, y, w, h = box
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(img.width, x + w + pad), min(img.height, y + h + pad)
    return x0, y0, x1 - x0, y1 - y0


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow
        return ImageFont.load_default()


def contact_sheet(tiles, out_path, tile_w=480, box_h=310, cols=3):
    """tiles: list of (label, PIL image). Labels drawn with PIL (some ffmpeg builds have no drawtext)."""
    if not tiles:
        return
    label_h = 28
    thumbs = []
    for label, im in tiles:
        t = im.convert("RGB")
        k = min(tile_w / t.width, box_h / t.height)  # fit inside the tile, whatever the shape
        t = t.resize((max(1, int(t.width * k)), max(1, int(t.height * k))))
        thumbs.append((label, t))
    tile_h = box_h + label_h
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tile_w + 8) + 8, rows * (tile_h + 8) + 8), "white")
    d = ImageDraw.Draw(sheet)
    f = font(18)
    for k, (label, t) in enumerate(thumbs):
        x = 8 + (k % cols) * (tile_w + 8)
        y = 8 + (k // cols) * (tile_h + 8)
        d.text((x, y + 4), label, fill="black", font=f)
        sheet.paste(t, (x, y + label_h))
    sheet.save(out_path, quality=85)


def park_stale(out_dir, name):
    """If an earlier run left a crop for this still, move it aside (never delete, never keep using it)."""
    old = os.path.join(out_dir, os.path.splitext(name)[0] + ".png")
    if os.path.exists(old):
        os.makedirs(os.path.join(out_dir, "_old"), exist_ok=True)
        dest, n = os.path.join(out_dir, "_old", os.path.basename(old)), 2
        while os.path.exists(dest):
            dest = os.path.join(out_dir, "_old", f"{os.path.splitext(os.path.basename(old))[0]}-{n}.png")
            n += 1
        os.rename(old, dest)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stills_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--overrides", help="JSON file: still name -> [x, y, w, h] | 'full' | 'skip'")
    ap.add_argument("--threshold", type=int, default=200, help="grey level counted as bright (0-255)")
    ap.add_argument("--pad", type=int, default=0, help="extra pixels kept around the found box")
    a = ap.parse_args()

    overrides = {}
    if a.overrides:
        with open(a.overrides, encoding="utf-8") as fh:
            overrides = json.load(fh)
    os.makedirs(a.out_dir, exist_ok=True)

    names = sorted(n for n in os.listdir(a.stills_dir) if n.lower().endswith((".png", ".jpg", ".jpeg")))
    record, box_tiles, crop_tiles, flagged, strip_check, need_look = {}, [], [], [], [], []
    for name in names:
        img = Image.open(os.path.join(a.stills_dir, name))
        sharing = recorder_sharing(img)
        share_tag = "SHARING" if sharing else "no share bar"
        ov = overrides.get(name)
        if ov == "skip":
            park_stale(a.out_dir, name)
            record[name] = {"mode": "skip", "recorder_sharing": sharing}
            box_tiles.append((f"{name}  SKIPPED  {share_tag}", img))
            continue
        if ov == "full":
            box, mode, fill = (0, 0, img.width, img.height), "override-full", None
        elif isinstance(ov, list) and len(ov) == 4:
            box, mode, fill = tuple(int(v) for v in ov), "override", None
        else:
            found, fill = find_share_box(img, a.threshold)
            if found is None:
                park_stale(a.out_dir, name)
                record[name] = {"mode": "NEEDS OVERRIDE", "recorder_sharing": sharing}
                flagged.append(name)
                box_tiles.append((f"{name}  NEEDS OVERRIDE  {share_tag}", img))
                continue
            box, mode = clamp_box(found, img, a.pad), "auto"
        before = box
        cut, strip = check_video_strip(img, box)
        if strip == "removed" and mode == "auto":
            box = cut                    # an override box is the user's call: flag only
        elif strip == "removed":
            strip = "check"
        if strip == "check" and mode == "auto":
            # fail closed: camera tiles may be inside the box and were not cut, so write NO crop.
            # A person looks at this still and gives a box by hand (or skips it).
            park_stale(a.out_dir, name)
            x, y, w, h = box
            record[name] = {"mode": "NEEDS LOOK (video strip?)", "box_found": [x, y, w, h],
                            "recorder_sharing": sharing, "video_strip": "check"}
            flagged.append(name)
            need_look.append(name)
            marked = img.convert("RGB")
            ImageDraw.Draw(marked).rectangle((x, y, x + w - 1, y + h - 1), outline="red",
                                             width=max(3, img.width // 300))
            box_tiles.append((f"{name}  NEEDS LOOK (video strip?)  {w}x{h}  {share_tag}", marked))
            continue
        if strip == "check":
            strip_check.append(name)
        x, y, w, h = box
        crop = img.crop((x, y, x + w, y + h))
        crop.save(os.path.join(a.out_dir, os.path.splitext(name)[0] + ".png"))
        record[name] = {"mode": mode, "box": [x, y, w, h], "recorder_sharing": sharing,
                        "video_strip": strip}
        if strip == "removed":
            record[name]["box_before_strip"] = list(before)
        if fill is not None:
            record[name]["fill"] = round(fill, 3)
        marked = img.convert("RGB")
        ImageDraw.Draw(marked).rectangle((x, y, x + w - 1, y + h - 1), outline="red",
                                         width=max(3, img.width // 300))
        strip_tag = {"none": "", "removed": "  strip removed", "check": "  VIDEO STRIP? check"}[strip]
        box_tiles.append((f"{name}  {mode}  {w}x{h}  {share_tag}{strip_tag}", marked))
        crop_tiles.append((f"{name}{strip_tag}", crop))

    with open(os.path.join(a.out_dir, "crops.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2)
    contact_sheet(box_tiles, os.path.join(a.out_dir, "contact_boxes.jpg"))
    contact_sheet(crop_tiles, os.path.join(a.out_dir, "contact_crops.jpg"))

    for name in names:
        r = record.get(name, {})
        extra = "  sharing" if r.get("recorder_sharing") else ""
        if r.get("video_strip") in ("removed", "check"):
            extra += f"  video strip: {r['video_strip']}"
        print(f"{name}: {r.get('mode')} {r.get('box', '')}{extra}")
    print(f"Sheets: {os.path.join(a.out_dir, 'contact_boxes.jpg')}  {os.path.join(a.out_dir, 'contact_crops.jpg')}")
    sharing_any = [n for n in names if record[n].get("recorder_sharing")]
    if sharing_any:
        not_shared = [n for n in names if not record[n].get("recorder_sharing")]
        print(f"Recorder shares their screen in {len(sharing_any)} still(s). "
              f"{len(not_shared)} still(s) have no share bar: keep one only if it shows the Zoom "
              f"window of someone else's share; otherwise it was not in the call.")
    if need_look:
        print(f"NEEDS LOOK, video strip? ({len(need_look)}): {', '.join(need_look)}. Camera tiles may be inside the "
              f"box and were not cut, so NO crop was written. Look at the still (the red box on contact_boxes.jpg), "
              f"then give a box by hand in the overrides file, or \"skip\" it.", file=sys.stderr)
    if strip_check:
        print(f"VIDEO STRIP? check ({len(strip_check)}): {', '.join(strip_check)}. These use your override box: "
              f"look at the crop and make sure no face shows.", file=sys.stderr)
    only_override = [n for n in flagged if n not in need_look]
    if only_override:
        print(f"NEEDS OVERRIDE ({len(only_override)}): {', '.join(only_override)}", file=sys.stderr)
    if flagged:
        sys.exit(2)


if __name__ == "__main__":
    main()
