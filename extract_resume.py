# extract_resume.py
import os
import fitz
from docx import Document

def extract_from_pdf(path: str) -> str:
    doc = fitz.open(path)
    return "".join(page.get_text() for page in doc)

def extract_from_docx(path: str) -> str:
    doc = Document(path)
    lines = []
    for para in doc.paragraphs:
        if para.text.strip():
            lines.append(para.text.strip())
    return "\n".join(lines)

import os
import fitz
from docx import Document


# =====================================================
# PDF READER
# =====================================================

def extract_from_pdf(pdf_path):

    text = ""

    doc = fitz.open(pdf_path)

    for page in doc:

        text += page.get_text()

    return text


# =====================================================
# DOCX READER
# =====================================================

def extract_from_docx(docx_path):

    doc = Document(docx_path)

    text = []

    for para in doc.paragraphs:

        text.append(para.text)

    return "\n".join(text)


# =====================================================
# RESUME EXTRACTOR
# =====================================================

def extract_resume(
        txt_path=None,
        pdf_path=None,
        docx_path=None
) -> str:

    # =================================================
    # TXT
    # =================================================

    if txt_path and os.path.exists(txt_path):

        print(f"Using TXT Resume: {txt_path}")

        with open(
            txt_path,
            "r",
            encoding="utf-8"
        ) as f:

            return f.read()

    # =================================================
    # DOCX
    # =================================================

    elif docx_path and os.path.exists(docx_path):

        print(
            f"Extracting DOCX: {docx_path}"
        )

        text = extract_from_docx(
            docx_path
        )

        with open(
            "resume.txt",
            "w",
            encoding="utf-8"
        ) as f:

            f.write(text)

        return text

    # =================================================
    # PDF
    # =================================================

    elif pdf_path and os.path.exists(pdf_path):

        print(
            f"Extracting PDF: {pdf_path}"
        )

        text = extract_from_pdf(
            pdf_path
        )

        with open(
            "resume.txt",
            "w",
            encoding="utf-8"
        ) as f:

            f.write(text)

        return text

    # =================================================
    # AUTO DETECT
    # =================================================

    elif os.path.exists("resume.txt"):

        print("Using existing resume.txt")

        with open(
            "resume.txt",
            "r",
            encoding="utf-8"
        ) as f:

            return f.read()

    elif os.path.exists("resume.docx"):

        print(
            "Extracting from resume.docx"
        )

        text = extract_from_docx(
            "resume.docx"
        )

        return text

    elif os.path.exists("resume.pdf"):

        print(
            "Extracting from resume.pdf"
        )

        text = extract_from_pdf(
            "resume.pdf"
        )

        return text

    # =================================================
    # NO RESUME
    # =================================================

    print(
        "No resume found"
    )

    return ""
if __name__ == "__main__":
    text = extract_resume()
    print("\n--- Preview (first 400 chars) ---")
    print(text[:400])