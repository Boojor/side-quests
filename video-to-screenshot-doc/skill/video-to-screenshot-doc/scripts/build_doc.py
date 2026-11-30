#!/usr/bin/env python3
"""
Build an editor-ready Word document that pairs captured video frames with the
transcript text spoken around each frame.

Usage (python-docx lives in the skill's venv, see SKILL.md, Prerequisites):
    ~/.local/share/video-to-screenshot-doc/venv/bin/python build_doc.py spec.json [output.docx]

The spec JSON describes the document. See the SKILL.md for how it is produced.

One video (the original schema, unchanged):
{
  "title": "Product demo: key screens",             # heading; falls back to "Frames", never to the file name
  "video_name": "clip",                             # optional, only names the output file
  "source_file": "/abs/path/to/video.mp4",          # optional, shown in header table
  "duration": "42:15",                              # optional, shown in header table
  "capture_prompt": "every dashboard screen ...",   # optional, shown in header table
  "url": "https://...",                             # optional, shown as a link
  "fields": [["Summary", "..."]],                   # optional labelled lines under the header
  "frames": [
    {
      "timestamp": "03:22",                  # human label, shown as the heading
      "seconds": 202.0,                       # optional, only used for sorting
      "image": "/abs/path/frame_0001.png",   # required
      "label": "Dashboard, overview",        # optional, short caption next to timestamp
      "transcript": "So this is the main...",# text spoken around this moment
      "lines": [["Host", "First, open..."]], # optional, speaker-attributed dialogue instead of transcript
      "notes": [{"label": "Note", "speaker": "Reviewer", "text": "..."}]  # optional
    }
  ]
}

Several videos in one document: replace "frames" with "videos", a list of sections.
Each section is shown as a heading with its own frames:
{
  "title": "Tutorial clips",
  "capture_prompt": "...",
  "videos": [
    {
      "title": "Setting up the project",           # section heading
      "source_file": "/abs/path/clip.mp4",          # optional
      "url": "https://...",                         # optional, shown as a link
      "duration": "0:45",                           # optional
      "fields": [["Summary", "Creates the project."]],  # optional labelled lines
      "frames": [ ...same frame objects as above... ]
    }
  ]
}

Landscape frames are embedded at full content width, as before. Portrait frames
(phone video, taller than wide) would run off the page at that width, so they are
placed small in a two-column table with their text beside them. If Pillow is
installed, oversized images are shrunk before embedding to keep the file small.

Missing images are reported (by file name only) but do not abort the whole document: better
to hand the editor a doc with one gap flagged than nothing at all.

An existing output file is never overwritten: a rerun writes name-2.docx, name-3.docx, ...
and says so.
"""

import io
import json
import os
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.image import Image as DocxImage
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

CONTENT_WIDTH_INCHES = 6.5  # fits inside default 1" margins on US Letter / A4
PORTRAIT_WIDTH_INCHES = 1.35  # a 9:16 still is then about 2.4" tall
MUTED = RGBColor(0x6B, 0x6B, 0x6B)
ACCENT = RGBColor(0x1A, 0x57, 0x9C)

try:
    from PIL import Image as PILImage
except ImportError:  # shrinking is a nicety; the doc still builds without it
    PILImage = None


def is_portrait(path):
    try:
        im = DocxImage.from_file(path)
        return im.px_height > im.px_width
    except Exception:
        return False


def shrunk(path, max_width):
    """Return the original path, or an in-memory JPEG copy no wider than max_width px.

    Nothing is written to disk: the shrunk copy only lives in memory while the document is built."""
    if PILImage is None:
        return path
    try:
        im = PILImage.open(path)
        if im.width <= max_width:
            return path
        im = im.convert("RGB").resize((max_width, int(im.height * max_width / im.width)))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        buf.seek(0)
        return buf
    except Exception:
        return path


def add_hyperlink(paragraph, url, text):
    r_id = paragraph.part.relate_to(
        url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1A579C")
    rpr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    run.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    run.append(t)
    link.append(run)
    paragraph._p.append(link)


def add_header_table(doc, spec, frame_count):
    """A small metadata block at the top so the producer knows the provenance."""
    rows = []
    if spec.get("source_file"):
        rows.append(("Source", os.path.basename(spec["source_file"])))
    if spec.get("duration"):
        rows.append(("Duration", str(spec["duration"])))
    if spec.get("capture_prompt"):
        rows.append(("Captured", spec["capture_prompt"]))
    rows.append(("Frames", str(frame_count)))
    if not rows:
        return
    table = doc.add_table(rows=len(rows), cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    for i, (k, v) in enumerate(rows):
        kcell, vcell = table.rows[i].cells
        kp = kcell.paragraphs[0]
        kr = kp.add_run(k)
        kr.bold = True
        kr.font.size = Pt(9)
        vp = vcell.paragraphs[0]
        vr = vp.add_run(v)
        vr.font.size = Pt(9)
    doc.add_paragraph()


def add_heading_line(container, frame, index, reuse_first=False):
    """[timestamp] label. reuse_first fills a table cell's empty first paragraph."""
    ts = frame.get("timestamp", "")
    label = frame.get("label", "")
    h = container.paragraphs[0] if reuse_first else container.add_paragraph()
    h.paragraph_format.space_before = Pt(0 if reuse_first else 12)
    # the heading moves to the next page with its image, never alone at a page bottom
    h.paragraph_format.keep_with_next = True
    tr = h.add_run(f"[{ts}]" if ts else f"Frame {index}")
    tr.bold = True
    tr.font.size = Pt(13)
    tr.font.color.rgb = ACCENT
    if label:
        lr = h.add_run(f"  {label}")
        lr.bold = True
        lr.font.size = Pt(13)


def add_text(container, frame):
    """Transcript or speaker lines, then any attributed notes."""
    lines = frame.get("lines") or []
    for who, text in lines:
        p = container.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.25)
        p.paragraph_format.space_before = Pt(4)
        if who:
            w = p.add_run(f"{who}: ")
            w.bold = True
            w.font.size = Pt(10.5)
        r = p.add_run(text)
        r.font.size = Pt(10.5)
        r.font.color.rgb = MUTED
    text = (frame.get("transcript") or "").strip()
    if text and not lines:
        tp = container.add_paragraph()
        tp.paragraph_format.left_indent = Inches(0.25)
        tp.paragraph_format.space_before = Pt(6)
        run = tp.add_run(text)
        run.font.size = Pt(10.5)
        run.font.color.rgb = MUTED

    # Attributed notes (e.g. a manager's follow-up message mapped to this frame)
    for note in frame.get("notes", []):
        speaker = (note.get("speaker") or "").strip()
        body = (note.get("text") or "").strip()
        if not body:
            continue
        np = container.add_paragraph()
        np.paragraph_format.left_indent = Inches(0.25)
        np.paragraph_format.space_before = Pt(8)
        label = note.get("label") or "Note"
        lr = np.add_run(f"{label}, {speaker}: " if speaker else f"{label}: ")
        lr.bold = True
        lr.font.size = Pt(10.5)
        lr.font.color.rgb = ACCENT
        qr = np.add_run(f"“{body}”")
        qr.italic = True
        qr.font.size = Pt(10.5)
        qr.font.color.rgb = ACCENT


def add_missing(paragraph, img, index):
    # the file name only: a full folder path from this computer must not land in a shared document
    wr = paragraph.add_run(f"[missing image: {os.path.basename(img) if img else 'no image given'}]")
    wr.italic = True
    wr.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    print(f"  WARNING: image not found for frame {index}: {img}", file=sys.stderr)


def add_frame(doc, frame, index):
    """Landscape frame: heading, full-width image, text below (the original layout)."""
    add_heading_line(doc, frame, index)
    img = frame.get("image")
    p = doc.add_paragraph()
    if img and os.path.isfile(img):
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(shrunk(img, 1600), width=Inches(CONTENT_WIDTH_INCHES))
    else:
        add_missing(p, img, index)
    add_text(doc, frame)


def add_portrait_run(doc, frames, start_index):
    """Consecutive portrait frames: one table, small image left, heading and text right."""
    table = doc.add_table(rows=len(frames), cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    left_w, right_w = PORTRAIT_WIDTH_INCHES + 0.15, CONTENT_WIDTH_INCHES - PORTRAIT_WIDTH_INCHES - 0.15
    for g, w in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), (left_w, right_w)):
        g.set(qn("w:w"), str(int(w * 1440)))
    for i, frame in enumerate(frames):
        # a row never splits across pages
        trpr = table.rows[i]._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        trpr.append(cant)
        left, right = table.rows[i].cells
        left.width, right.width = Inches(left_w), Inches(right_w)
        img = frame.get("image")
        if img and os.path.isfile(img):
            left.paragraphs[0].add_run().add_picture(shrunk(img, 600), width=Inches(PORTRAIT_WIDTH_INCHES))
        else:
            add_missing(left.paragraphs[0], img, start_index + i)
        add_heading_line(right, frame, start_index + i, reuse_first=True)
        add_text(right, frame)
    doc.add_paragraph()


def add_frames(doc, frames):
    # Stable chronological order if seconds provided
    frames = sorted(frames, key=lambda fr: fr.get("seconds", 0))
    if not frames:
        doc.add_paragraph("No frames were captured for this video.")
        return
    i = 0
    while i < len(frames):
        img = frames[i].get("image")
        if img and os.path.isfile(img) and is_portrait(img):
            j = i
            while j < len(frames) and frames[j].get("image") and os.path.isfile(frames[j]["image"]) \
                    and is_portrait(frames[j]["image"]):
                j += 1
            add_portrait_run(doc, frames[i:j], i + 1)
            i = j
        else:
            add_frame(doc, frames[i], i + 1)
            i += 1


def add_section(doc, section):
    # keep_with_next on everything above the frames, so a heading never sits alone at a page bottom
    h = doc.add_heading(section.get("title") or os.path.basename(section.get("source_file", "")) or "Video", level=1)
    h.paragraph_format.keep_with_next = True
    meta = [x for x in (os.path.basename(section.get("source_file", "")), section.get("duration")) if x]
    add_meta_and_fields(doc, section, meta)
    add_frames(doc, section.get("frames", []))


def add_meta_and_fields(doc, section, meta):
    """Optional 'file · duration · link' line, then labelled fields (e.g. Lesson: ...)."""
    if meta or section.get("url"):
        p = doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        r = p.add_run("  ·  ".join(meta) + ("  ·  " if meta and section.get("url") else ""))
        r.font.size = Pt(9)
        r.font.color.rgb = MUTED
        if section.get("url"):
            add_hyperlink(p, section["url"], "Watch the video")
    for label, text in section.get("fields", []):
        p = doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        lr = p.add_run(f"{label}: ")
        lr.bold = True
        lr.font.color.rgb = ACCENT
        p.add_run(text)


def free_name(path):
    """Never overwrite: if path exists, use name-2.ext, name-3.ext, ... (the first free one)."""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{stem}-{n}{ext}"):
        n += 1
    return f"{stem}-{n}{ext}"


def build(spec_path, out_path=None):
    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)

    sections = spec.get("videos")
    doc = Document()
    title = spec.get("title") or "Frames"   # never the video's file name: it can say something private
    doc.add_heading(title, level=0)
    if sections:
        add_header_table(doc, {"capture_prompt": spec.get("capture_prompt")},
                         sum(len(s.get("frames", [])) for s in sections))
        for section in sections:
            add_section(doc, section)
    else:
        frames = spec.get("frames", [])
        add_header_table(doc, spec, len(frames))
        add_meta_and_fields(doc, spec, [])  # source and duration are already in the header table
        add_frames(doc, frames)

    if not out_path:
        base = spec.get("video_name") or os.path.splitext(os.path.basename(spec_path))[0]
        out_path = os.path.join(os.path.dirname(os.path.abspath(spec_path)), f"{base}_frames.docx")

    wanted = out_path
    out_path = free_name(out_path)
    if out_path != wanted:
        print(f"  NOTE: {os.path.basename(wanted)} already exists; wrote {os.path.basename(out_path)} instead.",
              file=sys.stderr)
    doc.save(out_path)
    return out_path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    spec_path = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else None
    saved = build(spec_path, out_path)
    print(f"Saved: {saved}")
