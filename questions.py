import pymupdf
import sys
import os
import io
import time
import re
from collections import defaultdict
from PIL import Image

startTime = time.time()

if len(sys.argv) < 4:
    sys.exit(f"usage: {sys.argv[0]} <pdf> <outDir> <prefix> [mcq|normal]")

mode = sys.argv[4].lower() if len(sys.argv) > 4 else "normal"
isMcq = mode == "mcq"

doc = pymupdf.open(sys.argv[1])
outDir = sys.argv[2]
outPrefix = sys.argv[3]
os.makedirs(outDir, exist_ok=True)

print(f"[doc] {sys.argv[1]}: {doc.page_count} pages, mode={mode}\n")

candidates = []
marks = []
candidateSubquestions = []
subquestionMarkers = ("(a)", "(b)", "(c)", "(d)", "(e)", "(f)", "(g)", "(h)", "(j)",
                      "(i)", "(ii)", "(iii)", "(iv)", "(v)",
                      "(A)", "(B)", "(C)", "(D)", "(E)", "(F)", "(G)", "(H)", "(J)")

started = False
mcqSectionRe = re.compile(r"SECTION\s+1")

for page in doc:
    pageText = page.get_text()

    if isMcq and not started:
        if mcqSectionRe.search(pageText):
            started = True
            print(f"Started at page {page.number}")
        elif page.number >= 2:
            started = True
            print(f"[fallback] Started at page {page.number}")

    raw = page.get_text("dict")
    for block in raw["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).strip()
            if not text:
                continue
            lineX0, lineY0, lineX1, lineY1 = line["bbox"]

            if not isMcq and not started:
                if (("MARKS" in text
                     or "DO NOT WRITE IN THIS MARGIN" in text
                     or "Attempt ALL Questions" in text
                     or "SECTION 1" in text) # should be a tuple but i'm lazy
                        and lineX0 >= 0.75 * page.rect.width):
                    started = True
                    print(f"Started at page {page.number}")
                continue

            if not started:
                continue

            if isMcq and page.number < 2:
                continue

            if not isMcq:
                for span in line["spans"]:
                    st = span["text"].strip()
                    if not st:
                        continue
                    spanX0, spanY0, _, _ = span["bbox"]
                    if not (span["flags"] & 16):
                        continue
                    if spanX0 < 0.75 * page.rect.width:
                        continue
                    m = st.rstrip(".")
                    if m.isdigit():
                        marks.append((67, page.number, spanY0, int(m)))

            isQuestion = False
            xLimit = 0.15 if isMcq else 0.25
            if (text[0].isdigit()
                    and lineX0 < xLimit * page.rect.width
                    and "." in text):
                size = max(s["size"] for s in line["spans"])
                bold = any(s["flags"] & 16 for s in line["spans"])
                if bold or size > 10.5:
                    try:
                        qnum = int(text.split(".")[0])
                        candidates.append((qnum, page.number, lineY0))
                        isQuestion = True
                    except ValueError:
                        pass

            if (not isMcq and not isQuestion
                    and any(mk in text for mk in subquestionMarkers)):
                candidateSubquestions.append((6767, page.number, lineY0))

print("Finished analysing")
candidates.sort(key=lambda c: (c[1], c[2]))

def findParentQuestion(pageNumber, yPosition, questionPositions, tolerance=0):
    parentQnum = None
    for qnum, qPage, qY in questionPositions:
        if qPage > pageNumber:
            break
        if qPage == pageNumber and yPosition < qY - tolerance:
            break
        parentQnum = qnum
    return parentQnum

parentedSubquestions = []
for _, subPage, subY in candidateSubquestions:
    parentQnum = findParentQuestion(subPage, subY, candidates, tolerance=10)
    parentedSubquestions.append((parentQnum, subPage, subY))
candidateSubquestions = parentedSubquestions

parentedMarks = []
for _, markPage, markY, markValue in marks:
    parentQnum = findParentQuestion(markPage, markY, candidates, tolerance=5)
    parentedMarks.append((parentQnum, markPage, markY, markValue))
marks = parentedMarks

candidates = [c for c in candidates if 1 <= c[0] <= 40]

if isMcq:
    mcqOptionRe = re.compile(r"^[A-E](?:\s|\.|$)")
    def hasMcqOptions(pageNo, yStart, yEnd):
        found = set()
        for block in doc[pageNo].get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                ly = line["bbox"][1]
                if ly <= yStart:
                    continue
                if ly >= yEnd:
                    return len(found) >= 2
                txt = "".join(s["text"] for s in line["spans"]).strip()
                if mcqOptionRe.match(txt):
                    found.add(txt[0])
                    if len(found) >= 2:
                        return True
        return len(found) >= 2

    filteredMcq = []
    for qnum, pno, y0 in candidates:
        yEnd = min(y0 + 250, doc[pno].rect.height)
        if hasMcqOptions(pno, y0 + 5, yEnd):
            filteredMcq.append((qnum, pno, y0))
        else:
            print(f"  [mcq] Dropped Q{qnum} at page {pno} y={y0:.0f}")
    candidates = filteredMcq

filtered = []
seenQp = {}
for q, p, y in candidates:
    key = (q, p)
    if key in seenQp:
        oldY, oldIdx = seenQp[key]
        if y > oldY:
            filtered[oldIdx] = (q, p, y)
            seenQp[key] = (y, oldIdx)
    else:
        seenQp[key] = (y, len(filtered))
        filtered.append((q, p, y))
candidates = filtered

if not isMcq:
    filteredSeq = []
    maxQ = 0
    for q, p, y in candidates:
        if q <= maxQ:
            filteredSeq.append((q, p, y))
        elif maxQ == 0:
            filteredSeq.append((q, p, y))
            maxQ = q
        elif q <= maxQ + 3:
            filteredSeq.append((q, p, y))
            maxQ = q
        else:
            print(f"Removed Q{q} on page {p} (expected <= Q{maxQ+3})")
    candidates = filteredSeq

filtered = []
lastPageForQ = {}
for q, p, y in candidates:
    if q in lastPageForQ and p - lastPageForQ[q] > 2:
        print(f"  [filter] Dropped Q{q} page {p} (gap from last kept page {lastPageForQ[q]})")
        continue
    lastPageForQ[q] = p
    filtered.append((q, p, y))
candidates = filtered

byQnum = defaultdict(list)
for qnum, p, y in candidates:
    byQnum[qnum].append((p, round(y)))

qs = sorted(q for q in byQnum if q is not None)

error = False

print("\n=== Detection summary ===")
if not qs:
    print("no candidates found check the start gate")
else:
    print(f"Candidates:   {len(candidates)} total, {len(qs)} unique, Q{qs[0]}..Q{qs[-1]}")
    gaps = sorted(set(range(qs[0], qs[-1] + 1)) - set(qs))
    print(f"Gaps:         {gaps if gaps else 'none'}")

    dupes = [(q, byQnum[q]) for q in qs if len(byQnum[q]) > 1]
    if dupes:
        print(f"Duplicates:   {len(dupes)} question(s)")
        for q, positions in dupes:
            pages = {p for p, _ in positions}
            tag = ("expected (multi-page)" if len(pages) == len(positions) else "SAME PAGE !!! HATE CRIME?!?!?!")
            error = len(pages) != len(positions)
            print(f"  Q{q:>2}: {positions}  [{tag}]")

print(f"Subquestions: {len(candidateSubquestions)}")
print(f"len(marks):   {len(marks)}")

if error:
    print("\nPer question:")
    for q in qs:
        pages = sorted({p for p, _ in byQnum[q]})
        nSub = sum(1 for sq, _, _ in candidateSubquestions if sq == q)
        mks = [mv for mq, _, _, mv in marks if mq == q]
        print(f"  Q{q:>2}: pages {pages} | {nSub} subs | {len(mks)} marks → {sum(mks)}")

print("Sorted\n")

def questionRegionsNormal():
    firstStart = {}
    for qnum, p0, y0 in candidates:
        if qnum not in firstStart or (p0, y0) < firstStart[qnum]:
            firstStart[qnum] = (p0, y0)

    regions = []
    for qnum in sorted(firstStart):
        p0, y0 = firstStart[qnum]
        p1, y1 = p0, y0
        totalMarks = 0
        for markQnum, markPage, markY, markValue in marks:
            if markQnum != qnum:
                continue
            totalMarks += markValue
            if (markPage, markY) > (p1, y1):
                p1, y1 = markPage, markY
        regions.append((max(0, y0 - 20), y1 + 20, p0, p1, qnum, totalMarks))
    return regions

def questionRegionsMcq():
    firstStart = {}
    for qnum, p0, y0 in candidates:
        if qnum not in firstStart or (p0, y0) < firstStart[qnum]:
            firstStart[qnum] = (p0, y0)

    sortedQnums = sorted(firstStart)
    regions = []
    for i, qnum in enumerate(sortedQnums):
        p0, y0 = firstStart[qnum]
        if i + 1 < len(sortedQnums):
            p1, y1 = firstStart[sortedQnums[i + 1]]
        else:
            p1, y1 = p0, doc[p0].rect.height

        endY = y1 - 10 if p1 == p0 else y1
        regions.append((max(0, y0 - 20), endY, p0, p1, qnum, 0))
    return regions

def render(region):
    yStart, yEnd, pStart, pEnd, qnum, totalMarks = region

    crops = []
    if pStart == pEnd:
        crops.append((pStart, yStart, yEnd))
    else:
        crops.append((pStart, yStart, doc[pStart].rect.height))
        for p in range(pStart + 1, pEnd):
            crops.append((p, 0, doc[p].rect.height))
        crops.append((pEnd, 0, yEnd))

    parts = []
    for pno, yTop, yBot in crops:
        if yBot - yTop < 5:
            continue
        rect = pymupdf.Rect(0, yTop, doc[pno].rect.width, yBot)
        parts.append(doc[pno].get_pixmap(clip=rect, dpi=300))

    if not parts:
        return

    out = f"{outDir}/{outPrefix}_question_{qnum:02d}.png"

    if len(parts) == 1:
        parts[0].save(out)
        return

    imgs = [Image.frombytes("RGB", (p.width, p.height), p.samples) for p in parts]
    w = max(im.width for im in imgs)
    h = sum(im.height for im in imgs)
    canvas = Image.new("RGB", (w, h), "white")
    y = 0
    for im in imgs:
        canvas.paste(im, (0, y))
        y += im.height
    canvas.save(out)

regions = questionRegionsMcq() if isMcq else questionRegionsNormal()
for region in regions:
    render(region)

print("Rendered questions")
print(f"finished, took {time.time() - startTime:.1f} seconds")
