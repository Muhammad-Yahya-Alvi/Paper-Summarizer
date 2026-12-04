"""Step 3: TextRank = PageRank on the sentence graph."""


def textrank(graph, damping=0.85, max_iter=100, tol=1e-6):
    """Score every node. A node is important when important nodes are connected to it.
    Start with equal scores and repeat the update until the scores stop changing."""
    n = graph.n
    if n == 0:
        return []
    scores = [1.0 / n] * n
    out_weight = [graph.weighted_degree(i) for i in range(n)]

    for _ in range(max_iter):
        new_scores = [0.0] * n
        for i in range(n):
            total = 0.0
            for j, w in graph.neighbors(i).items():
                if out_weight[j] > 0:
                    total += (w / out_weight[j]) * scores[j]
            new_scores[i] = (1 - damping) / n + damping * total
        diff = sum(abs(new_scores[i] - scores[i]) for i in range(n))
        scores = new_scores
        if diff < tol:
            break
    return scores
