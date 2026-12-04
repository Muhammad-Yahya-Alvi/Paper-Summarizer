"""Tests for the Flask app that is deployed on Vercel."""
import io
from pathlib import Path

import pytest

import app as web

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
ARTICLE = (EXAMPLES / "sample_article.txt").read_text(encoding="utf-8")


@pytest.fixture()
def client():
    return web.app.test_client()


def summarize(client, **data):
    return client.post("/api/summarize", data=data)


def upload(client, content, name):
    return client.post("/api/summarize", data={"file": (io.BytesIO(content), name)}, content_type="multipart/form-data")


def test_pages_are_served(client):
    assert b"Paper Summarizer" in client.get("/").data
    assert all(client.get(p).status_code == 200 for p in ("/styles.css", "/app.js", "/favicon.svg"))


def test_summarize_text(client):
    r = summarize(client, text=ARTICLE, sentences="4", keywords="6")
    d = r.get_json()
    assert r.status_code == 200 and len(d["summary"]) == 4 and len(d["keywords"]) == 6
    assert d["source"] == "Pasted text" and d["num_sentences"] == 11
    assert all(x["sentence"] in d["summary"] for x in d["ranking"])


def test_summarize_files(client):
    for name in ("sample_article.txt", "sample_paper.docx", "sample_paper.pdf"):
        r = upload(client, (EXAMPLES / name).read_bytes(), name)
        assert r.status_code == 200 and r.get_json()["source"] == name


def test_numbers_are_clamped(client):
    d = summarize(client, text=ARTICLE, sentences="999", keywords="0").get_json()
    assert len(d["summary"]) <= 20 and len(d["keywords"]) >= 1


def test_input_errors(client, monkeypatch):
    assert "No input" in summarize(client).get_json()["error"]
    assert "No input" in summarize(client, text="   ").get_json()["error"]
    r = summarize(client, text="12 34 56")
    assert r.status_code == 422 and "scanned" in r.get_json()["error"]
    assert "Unsupported" in upload(client, b"abc", "x.exe").get_json()["error"]
    assert "could not be read" in upload(client, b"not a pdf", "bad.pdf").get_json()["error"]
    monkeypatch.setattr(web, "MAX_SENTENCES", 5)
    r = summarize(client, text=ARTICLE)
    assert r.status_code == 413 and "up to 5" in r.get_json()["error"]


def test_oversized_upload(client):
    r = upload(client, b"a" * (web.MAX_UPLOAD + 1000), "big.txt")
    assert r.status_code == 413 and "4 MB" in r.get_json()["error"]


def test_non_english_text_is_refused(client):
    other = ("machine learning ek aisi technology hai jo computer ko data se seekhne deti hai. is mein hum bohat saara data use karte hain "
             "aur model train karte hain. machine learning ka istemaal doctors bhi karte hain bimariyon ko pehchanne ke liye.")
    r = summarize(client, text=other)
    assert r.status_code == 422 and "English text only" in r.get_json()["error"]


def test_mixed_roman_urdu_never_appears_in_api_output(client):
    mixed = (
        "Machine learning helps computers identify useful patterns in large datasets. "
        "The model evaluates each feature before generating a prediction. "
        "Machine learning aik aisi technology hai jo computer ko data se seekhne deti hai. "
        "Hum model ko bohat sara data dete hain aur phir usay train karte hain. "
        "The evaluation results show improved performance on the test dataset. "
    )
    response = summarize(client, text=mixed, sentences="10", keywords="10")
    data = response.get_json()
    assert response.status_code == 200
    assert len(data["summary"]) == 3
    assert all("bohat" not in sentence.lower() and "hai" not in sentence.lower()
               for sentence in data["summary"])
