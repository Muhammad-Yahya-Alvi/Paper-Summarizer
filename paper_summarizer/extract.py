"""Step 1: read a PDF / DOCX / TXT file and remove research-paper noise."""
import io
import re


def read_file(name, data):
    """Return the raw text of an uploaded file. `data` is the file content as bytes."""
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if ext == "pdf":
        from pypdf import PdfReader
        pages = PdfReader(io.BytesIO(data)).pages
        return "\n".join(page.extract_text() or "" for page in pages)
    if ext == "docx":
        from docx import Document
        return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    if ext in ("txt", "md", ""):
        return data.decode("utf-8", errors="ignore")
    raise ValueError(f"Unsupported file type: .{ext} (use PDF, DOCX or TXT)")


def clean_paper_text(text):
    """Remove everything that is not running text: references, citations, captions, headings."""
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)             # classifi-\ncation -> classification
    text = _cut_references(text)
    text = _remove_citations(text)
    text = _remove_noise_lines(text)
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)               # line breaks inside a paragraph -> space
    return re.sub(r"\s+", " ", text).strip()


def _cut_references(text):
    """Drop everything after the last 'References' / 'Bibliography' heading (if it is in the second part)."""
    headings = list(re.finditer(r"\n\s*(references|bibliography)\s*\n", text, flags=re.I))
    if headings and headings[-1].start() > len(text) * 0.4:
        return text[:headings[-1].start()]
    return text


def _remove_citations(text):
    """Remove [1], [2, 3], [4-6] and (Smith et al., 2020)."""
    text = re.sub(r"\[\d+(?:\s*[,\u2013-]\s*\d+)*\]", "", text)
    return re.sub(r"\([A-Z][A-Za-z\-]+(?: et al\.?)?(?: and [A-Z][A-Za-z\-]+)?,? \d{4}[a-z]?\)", "", text)


def _is_heading(line, previous_ended_sentence):
    """A short line without final punctuation after a finished sentence, or a numbered title like '2 Methods'."""
    short_title = (len(line.split()) <= 10 and line[0].isupper()
                   and not line.endswith((".", "!", "?", ";", ",", ":")))
    numbered = re.fullmatch(r"(\d+\.?)+\s+[A-Z].{0,60}", line)
    return (short_title and previous_ended_sentence) or bool(numbered)


def _remove_noise_lines(text):
    """Drop page numbers, figure/table captions and headings."""
    kept, previous_ended_sentence = [], True
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            kept.append(raw)
            previous_ended_sentence = True
        elif re.fullmatch(r"\d{1,4}", line) or re.match(r"(fig(ure)?|table)\.?\s*\d+", line, flags=re.I):
            continue
        elif _is_heading(line, previous_ended_sentence):
            continue
        else:
            kept.append(raw)
            previous_ended_sentence = line.endswith((".", "!", "?"))
    return "\n".join(kept)
