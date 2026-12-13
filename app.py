"""Paper Summarizer web app (Flask).

Run locally:   python app.py      then open http://localhost:8000
On Vercel:     the `app` object below is the Python function; public/ is served by the CDN.
"""
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from paper_summarizer.codesummary import MAX_CODE_CHARS, summarize_code
from paper_summarizer.extract import clean_paper_text, read_file
from paper_summarizer.preprocess import is_english, is_english_sentence, split_sentences
from paper_summarizer.summarizer import summarize

PUBLIC = Path(__file__).resolve().parent / "public"
MAX_UPLOAD = int(4.4 * 1024 * 1024)      # Vercel rejects request bodies above about 4.5 MB
MAX_SENTENCES = 2000                     # graph building grows with the square of this

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0          # never serve a stale page or script


def error(message, status=400):
    return jsonify({"error": message}), status


def number(value, low, high, default):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


@app.errorhandler(413)
def too_large(_):
    return error("This file is larger than 4 MB, the limit of the online version. "
                 "Paste the text instead, use a smaller file, or run the app locally.", 413)


@app.post("/api/summarize")
def api_summarize():
    sentences = number(request.values.get("sentences"), 1, 20, 7)
    keywords = number(request.values.get("keywords"), 1, 30, 12)

    upload = request.files.get("file")
    if upload is not None and upload.filename:
        try:
            raw = read_file(upload.filename, upload.read())
        except ValueError as e:
            return error(str(e))
        except Exception:
            return error("This file could not be read. It may be damaged or password protected.")
        source = upload.filename
    else:
        raw, source = request.values.get("text", ""), "Pasted text"

    if not raw.strip():
        return error("No input yet. Upload a file or paste some text.")
    text = clean_paper_text(raw)
    if not is_english(text):
        return error("This text does not look like English. Paper Summarizer works with English text only.", 422)
    count = sum(1 for sentence in split_sentences(text) if is_english_sentence(sentence))
    if count == 0:
        return error("No readable English sentences were found. If this is a scanned PDF (pages stored as images) "
                     "it has no text layer and would need OCR first. Try a text-based PDF, a Word file, "
                     "or paste the text.", 422)
    if count > MAX_SENTENCES:
        return error(f"This document has {count:,} sentences. The online version handles up to "
                     f"{MAX_SENTENCES:,}. Try a shorter section, or run the app locally.", 413)

    r = summarize(text, sentences, keywords)
    return jsonify({
        "source": source, "words": len(raw.split()),
        "num_sentences": r["num_sentences"], "num_edges": r["num_edges"],
        "summary": r["summary"],
        "keywords": [{"word": w, "count": c} for w, c in r["keywords"]],
        "ranking": [{"sentence": s, "score": round(score, 6)} for s, score in r["ranking"]],
    })


@app.post("/api/summarize-code")
def api_summarize_code():
    """Summarize source code. JSON body: {"code": "...", "language": "auto", "filename": "", "keywords": 10}"""
    body = request.get_json(silent=True) or {}
    code = body.get("code")
    if not isinstance(code, str) or not code.strip():
        return error("No code yet. Paste some code, then press Summarize.")
    language = str(body.get("language") or "auto")
    filename = str(body.get("filename") or "")[:200]
    try:
        result = summarize_code(code, language, filename, number(body.get("keywords"), 1, 30, 10))
    except ValueError as e:
        return error(str(e), 413 if len(code) > MAX_CODE_CHARS else 422)
    except Exception:
        return error("This code could not be analysed. Check that the right language is selected and try again.", 422)
    result["source"] = filename or "Pasted code"
    return jsonify(result)


# Local use only: on Vercel the CDN serves public/ before these routes are reached.
@app.get("/")
def index():
    return send_from_directory(PUBLIC, "index.html")


@app.get("/<path:name>")
def static_file(name):
    return send_from_directory(PUBLIC, name)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=True)
