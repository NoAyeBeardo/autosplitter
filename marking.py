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
    segments = []
    started = False
    isMcq = False
    mcqAlreadySeen = False  
    with pdfplumber.open(path) as pdf:
        for pageNumber, page in enumerate(pdf.pages):
            pageText = re.sub(r"\s+", " ", page.extract_text() or "")

            if not started:
                if ("MARKING INSTRUCTIONS FOR EACH QUESTION" in pageText.upper()
                        or "MARKING INSTRUCTION FOR EACH QUESTION" in pageText.upper()):
                    started = True
                else:
                    continue

            tables = sorted(page.find_tables(), key=lambda t: t.bbox[1])
            for table in tables:
                rows = table.rows
                if not rows:
                    continue

                if not isMcq and not mcqAlreadySeen:
                    firstRow = rows[0]
                    texts = []
                    for cell in firstRow.cells:
                        if cell is not None:
                            texts.append(
                                (page.crop(cell).extract_text() or "").strip().lower()
                            )
                        else:
                            texts.append("")
                    if (len(texts) >= 3
                            and "question" in texts[0]
                            and "answer" in texts[1]
                            and "mark" in texts[2]):
                        isMcq = True

                # --- MCQ processing ---
                if isMcq:
                    mcqRowPresent = False
                    for row in rows:
                        cells = []
                        for c in row.cells:
                            cells.append(
                                (page.crop(c).extract_text() or "").strip()
                                if c else ""
                            )
                        if len(cells) >= 3:
                            if (cells[0].rstrip(".").isdigit()
                                    and cells[1].strip().upper() in {"A", "B", "C", "D", "E"}
                                    and cells[2].rstrip(".").isdigit()):
                                mcqRowPresent = True
                                break

                    if mcqRowPresent:
                        segments.append((pageNumber, "MCQ", table.bbox))
                        continue

                    print(f"[marking] page {pageNumber}: leaving MCQ mode "
                          f"(table no longer MCQ-shaped)")
                    isMcq = False
                    mcqAlreadySeen = True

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
                    segments.append((pageNumber, None, table.bbox))
                    continue

                questionRows = [i for i, q in enumerate(qnumPerRow)
                                if q is not None]
                if not questionRows:
                    segments.append((pageNumber, None, table.bbox))
                    continue

                firstQRow = questionRows[0]
                if firstQRow > 0:
                    segments.append((pageNumber, None, (
                        table.bbox[0],
                        rows[0].bbox[1],
                        table.bbox[2],
                        rows[firstQRow].bbox[1],
                    )))

                # One segment per question
                for j, startIdx in enumerate(questionRows):
                    endIdx = (questionRows[j + 1]
                              if j + 1 < len(questionRows) else len(rows))
                    top = rows[startIdx].bbox[1]
                    bottom = (rows[endIdx].bbox[1]
                              if endIdx < len(rows) else table.bbox[3])
                    segments.append((pageNumber, qnumPerRow[startIdx], (
                        table.bbox[0], top, table.bbox[2], bottom,
                    )))

    return segments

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

def renderMarkingGroup(srcDoc, group):
    qnum = group["qnum"]
    parts = []

    for pageNumber, bbox in group["pages"]:
        x0, top, x1, bottom = bbox
        rect = pymupdf.Rect(x0, top, x1, bottom)
        pix = srcDoc[pageNumber].get_pixmap(clip=rect, dpi=300)
        parts.append(pix)

    if not parts:
        print(f"[render] Q{qnum}: no pages, skipping")
        return

    if qnum == "MCQ":
        out = f"{sys.argv[2]}/{sys.argv[3]}answer_mcq.png"
    else:
        out = f"{sys.argv[2]}/{sys.argv[3]}answer_{qnum:02d}.png"

    if len(parts) == 1:
        parts[0].save(out)
        return

    images = [Image.frombytes("RGB", (p.width, p.height), p.samples)
              for p in parts]
    width = max(im.width for im in images)
    height = sum(im.height for im in images)
    canvas = Image.new("RGB", (width, height), "white")
    y = 0
    for im in images:
        canvas.paste(im, (0, y))
        y += im.height
    canvas.save(out)

scanned = scanMarkingScheme(sys.argv[1])
groups = groupPagesByQuestion(scanned)

src = pymupdf.open(sys.argv[1])
for group in groups:
    renderMarkingGroup(src, group)
    
print(f"rendered marking, took {time.time() - startTime:.1f}s")
