"""Keyword extraction: hash map of word statistics + heap for the top K.

Only informative words are kept. Stopwords (the, and, is, who ...), very short
words, numbers and generic filler words are skipped. Singular/plural forms are
merged, and words that appear across many sentences rank above words that are
repeated inside a single sentence.
"""
from .heap import top_k
from .preprocess import STOPWORDS

# These words Low-information words that are common in papers but make poor keywords.
GENERIC = set("""
paper papers study studies work works result results approach approaches method methods
number numbers way ways case cases example examples different important general following
possible common specific recent various set sets type types level levels form forms part parts
term terms time times thing things new good best better high higher low lower large larger
small smaller long short major minor key overall particular certain
able across agree appear appears based show shows shown showed found find finds
help helps provide provides provided include includes including known need needs needed
want wants view views real simple easy hard well fact kind lot lots point points
""".split())


def _stem(word):
    """Very light plural handling, only used to group words together."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ses", "xes", "zes", "ches", "shes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def is_keyword_candidate(word):
    return len(word) >= 3 and word.isalpha() and word not in STOPWORDS and word not in GENERIC


def extract_keywords(token_lists, k=8):
    """Return the K most important words as [(word, count), ...], best first."""
    counts = {}    # stem -> total occurrences          (hash map)
    spread = {}    # stem -> number of sentences using it (hash map)
    forms = {}     # stem -> {spelling: occurrences}    (hash map)
    for tokens in token_lists:
        seen = set()
        for w in tokens:
            if not is_keyword_candidate(w):
                continue
            s = _stem(w)
            counts[s] = counts.get(s, 0) + 1
            spellings = forms.setdefault(s, {})
            spellings[w] = spellings.get(w, 0) + 1
            if s not in seen:
                seen.add(s)
                spread[s] = spread.get(s, 0) + 1

    # score = how often + in how many different sentences; ties by count, then alphabet
    ranked = top_k((((counts[s] + spread[s], counts[s]), s) for s in counts), k)
    result = []
    for (_, count), stem in ranked:
        spelling = max(forms[stem].items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
        result.append((spelling, count))
    return result
