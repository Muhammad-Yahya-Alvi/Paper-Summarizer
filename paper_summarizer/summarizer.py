"""Ties the steps together: text -> summary sentences, keywords and scores."""
from .preprocess import split_sentences, tokenize, is_english_sentence
from .graph import build_sentence_graph
from .textrank import textrank
from .keywords import extract_keywords
from .heap import top_k


def summarize(text, num_sentences=3, num_keywords=8):
    # Keep English sentences only. TextRank is extractive, so filtering here
    # guarantees the summary and ranking cannot reproduce Roman Urdu input.
    sentences = [s for s in split_sentences(text) if is_english_sentence(s)]
    token_lists = [tokenize(s) for s in sentences]

    graph = build_sentence_graph(token_lists)                      # 2. sentence graph
    scores = textrank(graph)                                       # 3. TextRank scores

    k = min(num_sentences, len(sentences))                         # 4. best K sentences (heap)
    best = top_k(((scores[i], i) for i in range(len(sentences))), k)
    summary = [sentences[i] for i in sorted(i for _, i in best)]   #    shown in reading order

    keywords = extract_keywords(token_lists, num_keywords)         # 5. keywords
    ranking = [(sentences[i], s) for s, i in best]
    return {
        "summary": summary,
        "keywords": keywords,
        "ranking": ranking,
        "num_sentences": len(sentences),
        "num_edges": graph.edge_count(),
    }
