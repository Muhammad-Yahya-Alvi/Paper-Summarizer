"""Step 2: sentence graph (adjacency list) with cosine-similarity weights."""
import math


class Graph:
    """Weighted undirected graph stored as an adjacency list (dict of dicts)."""

    def __init__(self, n):
        self.n = n
        self.adj = {i: {} for i in range(n)}

    def add_edge(self, u, v, w):
        self.adj[u][v] = w
        self.adj[v][u] = w

    def neighbors(self, u):
        return self.adj[u]

    def weighted_degree(self, u):
        return sum(self.adj[u].values())

    def edge_count(self):
        return sum(len(v) for v in self.adj.values()) // 2


def word_counts(tokens):
    """hash map: word -> count"""
    counts = {}
    for w in tokens:
        counts[w] = counts.get(w, 0) + 1
    return counts


def cosine_similarity(a, b):
    """a, b are hash maps word -> weight."""
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = sum(v * b[w] for w, v in a.items() if w in b)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def tfidf_vectors(token_lists):
    """Each sentence -> {word: tf * idf}. Words that appear in every sentence
    get low weight, rare-but-meaningful words get high weight."""
    n = len(token_lists)
    df = {}
    for tokens in token_lists:
        for w in set(tokens):
            df[w] = df.get(w, 0) + 1
    vectors = []
    for tokens in token_lists:
        vec = {}
        for w, c in word_counts(tokens).items():
            idf = math.log((1 + n) / (1 + df[w])) + 1
            vec[w] = c * idf
        vectors.append(vec)
    return vectors


def build_sentence_graph(token_lists):
    """One node per sentence; two sentences that share words get an edge weighted by their similarity."""
    graph = Graph(len(token_lists))
    vectors = tfidf_vectors(token_lists)
    for i in range(len(vectors)):
        for j in range(i + 1, len(vectors)):
            similarity = cosine_similarity(vectors[i], vectors[j])
            if similarity > 0:
                graph.add_edge(i, j, similarity)
    return graph
