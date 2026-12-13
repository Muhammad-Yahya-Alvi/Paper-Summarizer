<p align="center">
  <img src="assets/banner.svg" alt="Paper Summarizer" width="100%">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.9%2B-000000?style=flat-square&logo=python&logoColor=white">
  <img alt="Flask" src="https://img.shields.io/badge/backend-Flask-000000?style=flat-square&logo=flask&logoColor=white">
  <img alt="Vercel" src="https://img.shields.io/badge/deploy-Vercel-000000?style=flat-square&logo=vercel&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-000000?style=flat-square">
</p>

<p align="center">
  Upload a research paper, get a short summary and the key terms it revolves around.<br>
  PDF, Word and text files.
</p>

---

## Overview

Paper Summarizer reads a document, builds a graph of its sentences, ranks them with **TextRank** and returns the most representative ones. Keywords are counted with a hash map and the top results are picked with a heap.

The summary is **extractive**: every sentence comes straight from the paper. No API key and no GPU are needed. The core data structures (graph, heap, hash maps) are written from scratch, without `heapq`, `networkx` or NLTK.

<p align="center">
  <img src="assets/ui-preview.svg" alt="Interface preview" width="85%">
</p>

## Features

- **Upload or paste.** PDF, DOCX, TXT and Markdown.
- **Built for papers.** Removes the references section, citations (`[12]`, `(Smith et al., 2020)`), captions, headings and page numbers.
- **Meaningful keywords.** Stopwords (the, and, is, who, ...), filler words and numbers are skipped; singular and plural are merged.
- **Details.** Keyword frequency chart, TextRank score of every selected sentence, download as `.txt`.
- **Code summarizer.** The **Summarize code** tab explains a source file: functions, classes, imports, complexity and the most central functions. Python, JavaScript, TypeScript, Java, C#, C, C++, Go, Rust, PHP and Ruby.
- **Deployable on Vercel.** Python backend (Flask), plain HTML/CSS/JS frontend.

## How it works

<p align="center">
  <img src="assets/pipeline.svg" alt="Processing pipeline" width="100%">
</p>

1. **Extract and clean** the text (`extract.py`).
2. **Build a sentence graph** (`graph.py`): each sentence is a node and a TF-IDF vector (hash map). Cosine similarity gives the weighted edges, stored as an adjacency list.
3. **Rank with TextRank** (`textrank.py`): PageRank-style iteration (damping 0.85) until the scores settle. A sentence is important when it is similar to many other important sentences.
4. **Select with a min-heap** (`heap.py`): the top K sentences and keywords in O(n log K); sentences are shown in reading order.
5. **Keywords** (`keywords.py`): ranked by occurrences plus the number of different sentences that use the word.

<p align="center">
  <img src="assets/textrank.svg" alt="TextRank scores converging" width="85%">
</p>

## Code summarizer

The third tab, **Summarize code**, takes pasted code or a code file and describes it in plain English. It uses the same data structures as the paper summarizer, and the code is only read, never executed.

1. **Scan** (`codesummary.py`): strings and comments are blanked out so they cannot be mistaken for code; lines are counted as code, comment or blank.
2. **Parse**: Python is parsed with the standard `ast` module. The other languages use regular expressions plus brace matching. If Python code has a syntax error, a simpler text-based parser is used and the page says so.
3. **Call graph** (`graph.py`): every function is a node, every call between two functions of the file is an edge.
4. **Rank with TextRank** (`textrank.py`): the same PageRank-style iteration finds the functions the rest of the file is built around.
5. **Select with the min-heap** (`heap.py`) the top functions and key terms. Key terms come from identifiers and comments and are counted with a hash map (`keywords.py`).
6. **Describe**: sentences about size, imports, classes, central functions, the entry point, the most complex function and how much is documented. Each function gets its docstring or comment, or a description derived from its name (`build_graph` becomes "Builds graph.").

Complexity is the number of branches plus one (`if`, loops, `and`/`or`, `catch`/`except` ...). Descriptions for languages other than Python are approximate, because they come from patterns and not from a full parser.

## Run it locally

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows      (macOS/Linux: source .venv/bin/activate)
python -m pip install -r requirements.txt
python app.py
```

Open http://localhost:8000.

Use it from Python:

```python
from paper_summarizer import summarize
from paper_summarizer.extract import read_file, clean_paper_text

text = clean_paper_text(read_file("paper.pdf", open("paper.pdf", "rb").read()))
result = summarize(text, num_sentences=5, num_keywords=10)
print(result["summary"], result["keywords"])
```

## Deploy on Vercel

1. Push the repository to GitHub.
2. Open [vercel.com/new](https://vercel.com/new), import the repository and press **Deploy**. No settings are needed.

Limits of the online version: files up to **4 MB** and documents up to **2,000 sentences**. Pasting text always works. Code up to **300,000 characters** (about 8,000 lines).

## Project structure

```text
app.py                  Flask backend: POST /api/summarize, POST /api/summarize-code
public/                 frontend (index.html, styles.css, app.js)
paper_summarizer/
  extract.py            read PDF / DOCX / TXT and clean paper noise
  preprocess.py         sentences, tokens, stopwords
  graph.py              adjacency-list graph, TF-IDF, cosine similarity
  textrank.py           PageRank-style sentence scores
  heap.py               min-heap and top-K
  keywords.py           hash-map keyword ranking
  summarizer.py         ties the steps together
  codesummary.py        code summarizer: scan, parse, call graph, TextRank, description
tests/                  pytest tests      (python -m pip install pytest, then python -m pytest)
examples/               sample article, PDF and DOCX
assets/                 images used in this README
```

## Limitations

- English text only. Text in another language is refused with a clear message.
- Scanned PDFs (pages as images) have no text and would need OCR.
- Some two-column PDFs interleave columns while extracting.
- Code summaries for languages other than Python are pattern based and can miss unusual syntax (for example macros or generated code).

## License

[MIT](README.md)


## English-only summarization

The summarizer uses extractive TextRank: it selects sentences from the source
rather than translating them. Roman Urdu detection now runs at sentence level,
and non-English/Roman Urdu sentences are excluded before summaries, keywords,
and sentence rankings are generated. Mixed documents can still be summarized
using their English sentences. Documents without usable English sentences are
rejected with an explanatory message.
