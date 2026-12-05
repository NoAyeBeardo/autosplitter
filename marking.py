import pdfplumber
import pymupdf
import sys
import io
import re
import time
from collections import defaultdict
from PIL import Image

startTime = time.time()

questionHead = re.compile(r"^\s*(\d{1,2})\b")

def scanMarkingScheme(path):
    allSegments = []
    started = False
    sawSection2 = False

    with pdfplumber.open(path) as pdf:
        for pageNumber, page in enumerate(pdf.pages):
            pageText = re.sub(r"\s+", " ", page.extract_text() or "")

            if not started:
                if ("MARKING INSTRUCTIONS FOR EACH QUESTION" in pageText.upper()
                        or "MARKING INSTRUCTION FOR EACH QUESTION" in pageText.upper()):
                    started = True
                else:
                    continue

            if not sawSection2 and re.search(r"\bSection\s+2\b", pageText, re.IGNORECASE):
                sawSection2 = True
                print(f"[marking] page {pageNumber}: Section 2 detected, switching to normal mode")

            tables = sorted(page.find_tables(), key=lambda t: t.bbox[1])
            for table in tables:
                rows = table.rows
                if not rows:
                    continue

                isMcq = not sawSection2

                qnumPerRow = []
                for row in rows:
                    cell = row.cells[0] if row.cells else None
                    qnum = None
                    if cell is not None:
                        text = (page.crop(cell).extract_text() or "").strip()
                        m = questionHead.match(text)
                        if m:
                            qnum = int(m.group(1))
                    qnumPerRow.append(qnum)

                if any(row.bbox is None for row in rows):
                    allSegments.append((isMcq, pageNumber, None, table.bbox))
                    continue

                questionRows = [i for i, q in enumerate(qnumPerRow) if q is not None]
                if not questionRows:
                    allSegments.append((isMcq, pageNumber, None, table.bbox))
                    continue

                firstQRow = questionRows[0]
                if firstQRow > 0:
                    allSegments.append((isMcq, pageNumber, None, (
                        table.bbox[0],
                        rows[0].bbox[1],
                        table.bbox[2],
                        rows[firstQRow].bbox[1],
                    )))

                for j, startIdx in enumerate(questionRows):
                    endIdx = (questionRows[j + 1]
                              if j + 1 < len(questionRows) else len(rows))
                    top = rows[startIdx].bbox[1]
                    bottom = (rows[endIdx].bbox[1]
                              if endIdx < len(rows) else table.bbox[3])
                    allSegments.append((isMcq, pageNumber, qnumPerRow[startIdx], (
                        table.bbox[0], top, table.bbox[2], bottom,
                    )))

    if not sawSection2:
        print("[marking] No Section 2 detected. Treating all segments as normal.")
        allSegments = [(False, p, q, b) for _, p, q, b in allSegments]

    mcqSegments = []      
    normalSegments = []       
    for isMcq, p, q, b in allSegments:
        if isMcq:
            mcqSegments.append((p, b))
        else:
            normalSegments.append((p, q, b))

    return mcqSegments, normalSegments


def groupPagesByQuestion(scannedPages):
    groups = []
    current = None

    for pageNumber, qnum, bbox in scannedPages:
        if qnum is not None and (current is None or qnum != current["qnum"]):
            current = {"qnum": qnum, "pages": []}
            groups.append(current)
        if current is None:
            print(f"[group] page {pageNumber} precedes any question, skipping")
            continue
        current["pages"].append((pageNumber, bbox))
    return groups


def stitchSegments(srcDoc, segments, outPath):
    parts = []
    for pageNumber, bbox in segments:
        x0, top, x1, bottom = bbox
        rect = pymupdf.Rect(x0, top, x1, bottom)
        parts.append(srcDoc[pageNumber].get_pixmap(clip=rect, dpi=300))

    if not parts:
        return

    if len(parts) == 1:
        parts[0].save(outPath)
        return

    imgs = [Image.frombytes("RGB", (p.width, p.height), p.samples) for p in parts]
    w = max(im.width for im in imgs)
    h = sum(im.height for im in imgs)
    canvas = Image.new("RGB", (w, h), "white")
    y = 0
    for im in imgs:
        canvas.paste(im, (0, y))
        y += im.height
    canvas.save(outPath)


def renderMarkingGroup(srcDoc, group):
    qnum = group["qnum"]
    out = f"{sys.argv[2]}/{sys.argv[3]}answer_{qnum:02d}.png"
    stitchSegments(srcDoc, group["pages"], out)


mcqSegments, normalSegments = scanMarkingScheme(sys.argv[1])
print(f"[marking] {len(mcqSegments)} MCQ segment(s), {len(normalSegments)} normal segment(s)")

src = pymupdf.open(sys.argv[1])

if mcqSegments:
    mcqOut = f"{sys.argv[2]}/{sys.argv[3]}answer_mcq.png"
    stitchSegments(src, mcqSegments, mcqOut)
    print(f"[marking] MCQ answer grid → {mcqOut}")

for group in groupPagesByQuestion(normalSegments):
    renderMarkingGroup(src, group)

print(f"rendered marking, took {time.time() - startTime:.1f}s")
