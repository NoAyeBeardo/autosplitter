# autosplitter
This is a program that will automatically split a question paper and marking instruction into individual images and label them by paper and question number
## Dependencies:  
PyMuPDF  
PDFPlumber  
## Usage:  
python3 searcher.py (nat5, higher, advanced) (concise, no)  
the folders with the papers should be one directory back from this  
i recommend setting up a venv (i have mine in this directory)  
it works on my machine (TM) (if you don't use arch linux i have no guarantees)  
## Notes:  
question.py splits questions  
marking.py splits marking instructions  
all variables in camelCase (C++ habits)  
