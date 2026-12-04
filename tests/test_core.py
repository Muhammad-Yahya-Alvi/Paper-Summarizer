"""Tests for the summarizer itself: heap, preprocessing, graph, TextRank, keywords, extraction."""
import random
from pathlib import Path

import pytest

from paper_summarizer import summarize
from paper_summarizer.extract import clean_paper_text, read_file
from paper_summarizer.graph import Graph, build_sentence_graph, cosine_similarity
from paper_summarizer.heap import MinHeap, top_k
from paper_summarizer.keywords import extract_keywords
from paper_summarizer.preprocess import is_english, is_english_sentence, split_sentences, tokenize
from paper_summarizer.textrank import textrank

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
ARTICLE = (EXAMPLES / "sample_article.txt").read_text(encoding="utf-8")


# ----------------------------------------------------------------------- heap
def test_heap_pops_sorted():
    data = [random.randint(0, 999) for _ in range(200)]
    h = MinHeap()
    for x in data:
        h.push(x)
    assert [h.pop() for _ in data] == sorted(data)
    with pytest.raises(IndexError):
        h.pop()


def test_top_k():
    data = [(random.random(), i) for i in range(100)]
    assert top_k(data, 5) == sorted(data, reverse=True)[:5]
    assert top_k([], 3) == [] and top_k([(1, "a")], 0) == [] and top_k([(1, "a")], 9) == [(1, "a")]


# -------------------------------------------------------------- preprocessing
def test_sentence_splitting_keeps_abbreviations_and_decimals():
    text = ("This was shown by Smith et al. in a recent large scale study of text. "
            "The model reached an accuracy of 93.5 percent on the held out data.")
    assert len(split_sentences(text)) == 2


def test_fragments_are_dropped():
    assert split_sentences("Table 1. 12 45 78 90 11 22 33 44 55 66 77 88. A proper sentence has enough words to stay.") \
        == ["A proper sentence has enough words to stay."]


def test_stopwords_and_digits_removed():
    assert tokenize("The 3 graphs are very useful") == ["graphs", "useful"]
    for w in ("the", "and", "is", "who", "which", "were", "between", "however"):
        assert tokenize(w) == []


def test_only_english_is_accepted():
    assert is_english(ARTICLE) and is_english("") and is_english("Too short to tell.")
    other = ("machine learning ek aisi technology hai jo computer ko data se seekhne deti hai. is mein hum bohat saara data use karte hain "
             "aur model train karte hain. machine learning ka istemaal doctors bhi karte hain bimariyon ko pehchanne ke liye.")
    french = "Le système utilise un graphe de phrases pour calculer les scores de chaque phrase dans le document et choisir les meilleures pour le résumé final."
    arabic_script = "یہ پروجیکٹ ہم نے بنایا ہے اور اس میں ہم متن کا خلاصہ کرتے ہیں۔ " * 3
    assert not is_english(other) and not is_english(french) and not is_english(arabic_script)


# ------------------------------------------------------------- graph, TextRank
def test_cosine_and_graph():
    v = {"graph": 2.0, "heap": 1.0}
    assert cosine_similarity(v, v) == pytest.approx(1.0)
    assert cosine_similarity({"a": 1}, {"b": 1}) == 0.0
    g = build_sentence_graph([["neural", "network"], ["neural", "model"], ["banana", "bread"]])
    assert 1 in g.neighbors(0) and g.neighbors(2) == {} and g.edge_count() == 1


def test_textrank_hub_wins_and_scores_sum_to_one():
    g = Graph(5)
    for i in range(1, 5):
        g.add_edge(0, i, 1.0)
    scores = textrank(g)
    assert scores.index(max(scores)) == 0 and sum(scores) == pytest.approx(1.0, abs=1e-6)
    assert textrank(Graph(0)) == []


# -------------------------------------------------------------------- keywords
def test_keywords_skip_stopwords_filler_and_merge_plurals():
    tokens = [tokenize(t) for t in ["The model and the models are who we use", "And who is the model that results need"]]
    words = [w for w, _ in extract_keywords(tokens, 10)]
    assert words == ["model"]                              # plural merged, "results" is filler
    assert extract_keywords([["graph", "graph", "heap"], ["graph", "heap", "trie"]], 2) == [("graph", 3), ("heap", 2)]


def test_spread_beats_single_sentence_repeats():
    assert extract_keywords([["alpha"] * 3, ["beta"], ["beta"], ["beta"]], 1)[0][0] == "beta"


# ------------------------------------------------------------------ summarizer
def test_summarize():
    r = summarize(ARTICLE, 3, 5)
    assert len(r["summary"]) == 3 and len(r["keywords"]) == 5 and r["num_sentences"] == 11
    assert all(s in ARTICLE for s in r["summary"])
    assert [ARTICLE.index(s) for s in r["summary"]] == sorted(ARTICLE.index(s) for s in r["summary"])
    assert r["keywords"][0][0] in {"artificial", "intelligence"}
    assert len(summarize(ARTICLE, 500)["summary"]) == 11
    assert summarize("", 3)["summary"] == [] and summarize("Short.", 3)["summary"] == []


# ------------------------------------------------------------------ extraction
def test_clean_paper_text():
    body = "Neural networks learn representations from data [1]. " * 30
    out = clean_paper_text(f"Paper Title\n\n{body}\n\nReferences\n[1] A. Author, A paper, 2020.\n")
    assert "[1]" not in out and "A. Author" not in out and "Neural networks learn" in out
    assert "classification" in clean_paper_text("text classifi-\ncation works well here")


def test_read_files():
    assert read_file("a.txt", b"hello") == "hello"
    with pytest.raises(ValueError):
        read_file("data.xyz", b"1")
    for name in ("sample_paper.docx", "sample_paper.pdf"):
        assert "artificial intelligence" in read_file(name, (EXAMPLES / name).read_bytes()).lower()


def test_roman_urdu_sentences_are_filtered_from_summary():
    mixed = (
        "Machine learning helps computers identify useful patterns in large datasets. "
        "The model evaluates each feature before generating a prediction. "
        "Machine learning aik aisi technology hai jo computer ko data se seekhne deti hai. "
        "Hum model ko bohat sara data dete hain aur phir usay train karte hain. "
        "The evaluation results show improved performance on the test dataset. "
    )
    result = summarize(mixed, 10, 10)
    assert len(result["summary"]) == 3
    assert all(is_english_sentence(sentence) for sentence in result["summary"])
    assert all(is_english_sentence(sentence) for sentence, _ in result["ranking"])


def test_roman_urdu_only_is_not_english():
    roman_urdu = (
        "Machine learning aik aisi technology hai jo computer ko data se seekhne deti hai. "
        "Hum bohat sara data use karte hain aur model train karte hain."
    )
    assert not is_english(roman_urdu)
