import sys
import os
import re
import subprocess

subjects = []
years = {}

iCantSpellConscicse = False

if sys.argv[2] == "concise":
    iCantSpellConscicse = True
    print("concise mode")

with os.scandir(f"../papers/{sys.argv[1]}") as dih:
    for file in dih:
        if file.is_dir():
            subjects.append(file.name)
            years[file.name] = []

for i in subjects:
    with os.scandir(f"../papers/{sys.argv[1]}/{i}") as dih:
        for file in dih:
            if file.is_dir() and file.name.isdigit():
                years[i].append(file.name)

toConvert = str(input("What subject to convert? "))

for year in years[toConvert]:
    yearDir = f"../papers/{sys.argv[1]}/{toConvert}/{year}"

    print(f"cleaning up {yearDir}")
    with os.scandir(yearDir) as dih:
        for file in dih:
            if not file.is_file():
                continue
            nameLower = file.name.lower()
            isCleanPdf = nameLower.endswith(".pdf") and "assignment" not in nameLower
            if isCleanPdf:
                continue
            if not iCantSpellConscicse:
                print(f"  Deleting: {file.name}")
            os.remove(file.path)

    os.remove(f"{yearDir}/locations.txt")
    with open("{yearDir}/locations.txt", "w") as file:
        file.write(f"Subject: {toConvert}")
        file.close()

    pdfs = []
    with os.scandir(yearDir) as dih:
        for file in dih:
            if file.is_file() and file.name.lower().endswith(".pdf"):
                if "assignment" not in file.name.lower():
                    pdfs.append(file)

    pdfs.sort(key=lambda f: f.name)

    hasP1 = any("Paper1" in f.name for f in pdfs)
    hasP2 = any("Paper2" in f.name for f in pdfs)

    for file in pdfs:
        if "Marking" in file.name:
            m = re.search(r"(Marking\d*)\.pdf$", file.name, re.IGNORECASE)
            prefix = f"{year}_{m.group(1)}" if m else f"{year}_{file.stem}"
            subprocess.run(
                ["python3", "marking.py", f"{yearDir}/{file.name}", yearDir, prefix],
                check=True,
            )

        elif "Paper" in file.name:
            if "Paper1" not in file.name and "Paper2" not in file.name and hasP1 and hasP2:
                print(f"  skipping combined paper: {file.name}")
                continue

            m = re.search(r"(Paper\d*)\.pdf$", file.name, re.IGNORECASE)
            prefix = f"{year}_{m.group(1)}" if m else f"{year}_{file.stem}"

            isMcqSubject = any(sub in toConvert.lower() for sub in ("physics", "chem", "bio"))
            startPage = 4 if isMcqSubject else 2
            mode = "mcq" if (isMcqSubject and "Paper1" in file.name) else "normal"

            print(f"  questions {file.name}  (mode={mode})")
            subprocess.run(
                ["python3", "questions.py", f"{yearDir}/{file.name}", yearDir, prefix, mode, str(startPage), f"../papers/{sys.argv[1]}/{toConvert}"],
                check=True,
            )
