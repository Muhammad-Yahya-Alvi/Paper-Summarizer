"""Code summarizer: describes what a source file contains.

It follows the same idea as the paper summarizer and reuses its data structures:

  1. scan     blank out strings and comments, count code / comment / blank lines
  2. parse    find imports, classes and functions
              (Python: the standard `ast` module, other languages: regex + brace matching)
  3. graph    build a function call graph             (graph.py, adjacency list)
  4. rank     TextRank on the call graph finds the central functions   (textrank.py)
  5. select   best K with the min-heap                (heap.py)
  6. terms    key terms from identifiers and comments (keywords.py: hash map + heap)
  7. describe turn the facts into short English sentences

The code is only read, never executed. No third-party packages are needed.
"""
import ast
import re
from bisect import bisect_right

from .graph import Graph
from .heap import top_k
from .keywords import extract_keywords
from .textrank import textrank

MAX_CODE_CHARS = 300_000          # about 8,000 lines
MAX_RANK_NODES = 1500             # the call graph is skipped above this many functions
MAX_FUNCTIONS_SHOWN = 150
MAX_CLASSES_SHOWN = 60
MAX_IMPORTS_SHOWN = 40

LANGUAGES = {
    "python": "Python", "javascript": "JavaScript", "typescript": "TypeScript", "java": "Java",
    "csharp": "C#", "c": "C", "cpp": "C++", "go": "Go", "rust": "Rust", "php": "PHP", "ruby": "Ruby",
}

EXTENSIONS = {
    "py": "python", "pyw": "python", "js": "javascript", "jsx": "javascript", "mjs": "javascript",
    "cjs": "javascript", "ts": "typescript", "tsx": "typescript", "java": "java", "cs": "csharp",
    "c": "c", "h": "c", "cpp": "cpp", "cc": "cpp", "cxx": "cpp", "hpp": "cpp", "hh": "cpp",
    "go": "go", "rs": "rust", "php": "php", "rb": "ruby",
}

# line comment markers, block comment, triple-quoted strings, multi-line backtick strings
_SYNTAX = {
    "python": (("#",), None, True, False),
    "ruby": (("#",), None, False, False),
    "javascript": (("//",), ("/*", "*/"), False, True),
    "typescript": (("//",), ("/*", "*/"), False, True),
    "java": (("//",), ("/*", "*/"), False, False),
    "csharp": (("//",), ("/*", "*/"), False, False),
    "c": (("//",), ("/*", "*/"), False, False),
    "cpp": (("//",), ("/*", "*/"), False, False),
    "go": (("//",), ("/*", "*/"), False, True),
    "rust": (("//",), ("/*", "*/"), False, False),
    "php": (("//", "#"), ("/*", "*/"), False, False),
}
_CHAR_QUOTE_LANGS = {"java", "csharp", "c", "cpp", "go", "rust"}   # 'x' is a character, not a string


# ---------------------------------------------------------------------------
# language detection
# ---------------------------------------------------------------------------
_SIGNATURES = {
    "python": [(r"^\s*def \w+\(.*\)\s*(->.*)?:\s*$", 3), (r"^\s*(import \w+|from [\w.]+ import )", 2),
               (r"\bself\.\w+", 2), (r"^\s*elif\b", 2), (r"if __name__ ==", 3), (r"^\s*class \w+.*:\s*$", 2),
               (r"^\s*(print\()", 1)],
    "javascript": [(r"\b(const|let|var) \w+\s*=", 2), (r"=>", 2), (r"\bfunction\b", 2), (r"console\.log", 3),
                   (r"\brequire\(", 2), (r"^\s*export\b", 2), (r"===", 2), (r"\bdocument\.", 2)],
    "typescript": [(r":\s*(string|number|boolean|void|any)\b", 3), (r"^\s*interface \w+", 3), (r"\bimplements\b", 1),
                   (r"<\w+(\[\])?>\(", 1), (r"^\s*(export )?type \w+\s*=", 3), (r"\breadonly\b", 1)],
    "java": [(r"public static void main", 4), (r"System\.out\.", 3), (r"^\s*import java", 4),
             (r"^\s*package [\w.]+;", 2), (r"\b(public|private|protected) (static )?(final )?(class|void|int|String)\b", 2),
             (r"\bextends \w+", 1), (r"@Override", 2)],
    "csharp": [(r"^\s*using System", 4), (r"^\s*namespace [\w.]+", 3), (r"Console\.Write", 3), (r"\{ get; (private )?set; \}", 3),
               (r"\b(public|private|internal) (static )?(async )?(class|void|int|string|Task)\b", 1), (r"\bvar \w+ = new\b", 2)],
    "c": [(r"#include\s*<std\w+\.h>", 4), (r"\bprintf\(", 3), (r"\bint main\s*\(", 3), (r"#define\b", 2), (r"\bmalloc\(", 2),
          (r"\bstruct \w+\s*\{", 1)],
    "cpp": [(r"#include\s*<(iostream|vector|string|map|algorithm)>", 4), (r"\bstd::", 4), (r"\bcout\b", 3),
            (r"\btemplate\s*<", 3), (r"\bnamespace \w+", 1), (r"\b\w+::\w+\(", 2), (r"\bnullptr\b", 2)],
    "go": [(r"^package \w+", 4), (r"^func ", 3), (r":=", 2), (r"\bfmt\.", 3), (r"^import \(", 2), (r"\bgo func\b", 2)],
    "rust": [(r"\bfn \w+", 3), (r"\blet mut\b", 4), (r"println!", 4), (r"^\s*impl\b", 2), (r"^\s*use std", 3), (r"->\s*\w+\s*\{", 1)],
    "php": [(r"<\?php", 5), (r"\$\w+", 2), (r"\bfunction \w+\(", 1), (r"->\w+", 1), (r"\becho\b", 2)],
    "ruby": [(r"^\s*def \w+", 2), (r"^\s*end\s*$", 3), (r"\bputs\b", 2), (r"^\s*require ['\"]", 2), (r"attr_(accessor|reader)", 3),
             (r"^\s*(class|module) [A-Z]", 1), (r"\|\w+\|", 1)],
}


def detect_language(code, filename="", hint="auto"):
    """Return a language key. A hint or a known file extension wins over guessing."""
    if hint in LANGUAGES:
        return hint
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in EXTENSIONS:
        return EXTENSIONS[ext]
    scores = {}
    for lang, rules in _SIGNATURES.items():
        scores[lang] = sum(min(len(re.findall(p, code, flags=re.M)), 3) * w for p, w in rules)
    scores["typescript"] += scores["javascript"] // 2 if scores["typescript"] >= 3 else 0
    scores["cpp"] += scores["c"] // 3 if scores["cpp"] >= 3 else 0
    best = max(scores, key=lambda k: (scores[k], k))
    if scores[best] < 3:
        raise ValueError("Could not tell which programming language this is. Pick the language from the list "
                         "and try again.")
    return best


# ---------------------------------------------------------------------------
# step 1: scan (blank out strings and comments)
# ---------------------------------------------------------------------------
def _comment_text(raw):
    text = re.sub(r"</?\w+[^>]*>", " ", raw)                 # /// <summary> ... </summary>
    text = text.strip().lstrip("/*#!").strip().rstrip("*/").strip()
    return re.sub(r"\s+", " ", text)


def _scan(code, lang):
    """Return (clean, comment_text, comment_touch). `clean` has the same length and the same line
    breaks as `code`, with every comment and the inside of every string replaced by spaces."""
    markers, block, triple, backtick = _SYNTAX[lang]
    tokens = []
    if triple:
        tokens += ['"""', "'''"]
    tokens += [re.escape(m) for m in markers]
    if block:
        tokens.append(re.escape(block[0]))
    tokens += ['"', "'"] + (["`"] if backtick else [])
    pattern = re.compile("|".join(tokens))

    out = list(code)
    comment_text, touched = {}, set()
    n = len(code)

    def blank(a, b):
        for k in range(a, b):
            if out[k] != "\n":
                out[k] = " "

    pos = base_i = 0
    line = 1
    while pos < n:
        m = pattern.search(code, pos)
        if not m:
            break
        i, tok = m.start(), m.group()
        line += code.count("\n", base_i, i)
        base_i = i
        line_begin = code.rfind("\n", 0, i) + 1
        at_line_start = not code[line_begin:i].strip()

        if tok in markers:
            end = code.find("\n", i)
            end = n if end == -1 else end
            text = _comment_text(code[i + len(tok):end])
            if text:
                comment_text[line] = text
            touched.add(line)
            blank(i, end)
            pos = end
        elif block and tok == block[0]:
            close = code.find(block[1], i + len(tok))
            end = n if close == -1 else close + len(block[1])
            for k, part in enumerate(code[i:end].split("\n")):
                text = _comment_text(part)
                if text:
                    comment_text[line + k] = text
                touched.add(line + k)
            blank(i, end)
            pos = end
        elif triple and tok in ('"""', "'''"):
            close = code.find(tok, i + 3)
            end = n if close == -1 else close + 3
            if at_line_start:                                   # a docstring, count it as comment
                for k, part in enumerate(code[i:end].split("\n")):
                    text = part.strip(" \t\"'")
                    if text:
                        comment_text[line + k] = text
                    touched.add(line + k)
            blank(i, end)
            pos = end
        else:                                                   # a quote
            multiline = tok == "`"
            j = i + 1
            limit = i + 6 if (tok == "'" and lang in _CHAR_QUOTE_LANGS) else n
            while j < n and j < limit:
                c = code[j]
                if c == "\\":
                    j += 2
                    continue
                if c == tok or (c == "\n" and not multiline):
                    break
                j += 1
            if j < n and j < limit and code[j] == tok:
                blank(i + 1, j)
                pos = j + 1
            else:
                pos = i + 1                                     # a lone apostrophe, not a string
    return "".join(out), comment_text, touched


# ---------------------------------------------------------------------------
# helpers shared by all parsers
# ---------------------------------------------------------------------------
_CONTROL = set("""if for while switch catch return function sizeof typeof new delete throw await yield elif else
def class lambda do try with using lock foreach unless until when case match fn func synchronized assert
elsif rescue and or not in is""".split())


def _split_params(text):
    out, depth, cur = [], 0, []
    for ch in text:
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return [p.strip() for p in out if p.strip()]


def _param_name(p, lang):
    p = p.strip()
    if not p:
        return None
    if lang == "php":
        m = re.search(r"&?\$\w+", p)
        return m.group(0) if m else None
    p = re.split(r"(?<![=!<>])=(?!=)", p, maxsplit=1)[0].strip()      # drop the default value
    if lang in ("java", "csharp", "c", "cpp"):
        if p in ("void", ""):
            return None
        idents = re.findall(r"[A-Za-z_]\w*", re.sub(r"\[[^\]]*\]", "", p))
        idents = [w for w in idents if w not in ("const", "final", "unsigned", "struct", "ref", "out", "params", "this")]
        return idents[-1] if len(idents) >= 2 else None
    if lang == "go":
        m = re.match(r"([A-Za-z_]\w*)", p)
        return m.group(1) if m else None
    p = re.sub(r"^(?:(?:public|private|protected|readonly|override)\s+)+", "", p)
    if p.startswith(("{", "[")):
        return "{...}" if p[0] == "{" else "[...]"
    m = re.match(r"(?:mut\s+)?(?:&\s*)?(?:mut\s+)?(?:\.\.\.|\*\*|\*|&)?([A-Za-z_$][\w$]*)", p)
    return m.group(1) if m else None


def _params(text, lang):
    names = [_param_name(p, lang) for p in _split_params(text or "")]
    return [n for n in names if n and n not in ("self", "cls", "this", "&self", "mut")]


_CALL = re.compile(r"(?:([\w$\])]+)\s*(?:\.|->|::)\s*)?([A-Za-z_$][\w$]*)\s*\(")
_SELF_NAMES = {"this", "self", "$this", "super", "static", "parent", "cls", "$self", "base"}


def _calls_in(body):
    """(all called names, names called plainly as f() or self.f()). A call like obj.f() may be another class' f."""
    seen, plain = [], set()
    for m in _CALL.finditer(body):
        name = m.group(2)
        if name in _CONTROL:
            continue
        if name not in seen:
            seen.append(name)
        if m.group(1) is None or m.group(1) in _SELF_NAMES:
            plain.add(name)
    return seen, plain


_BRANCH = re.compile(r"\b(?:if|elif|elsif|for|foreach|while|until|case|catch|except|rescue|when|unless|and|or)\b|&&|\|\||\s\?\s")


def _complexity(body):
    return 1 + len(_BRANCH.findall(body))


def _first_sentence(text, limit=170):
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return ""
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", text) if x]
    # a docstring that starts with "param: meaning" is not a description, use the next sentence
    sentence = next((x for x in sentences if not re.match(r"[a-z_]\w*\s*:", x)), sentences[0])
    if len(sentence) > limit:
        sentence = sentence[:limit].rsplit(" ", 1)[0] + "..."
    sentence = sentence[0].upper() + sentence[1:]
    return sentence if sentence.endswith((".", "!", "?")) else sentence + "."


def _words(name):
    name = name.strip("_$#")
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return [w.lower() for w in re.split(r"[\s_]+", name) if w]


_SPECIAL = {
    "__init__": "Initializes a new instance.", "constructor": "Initializes a new instance.",
    "__str__": "Returns the text form of the object.", "__repr__": "Returns the debug text form of the object.",
    "__len__": "Returns the number of items.", "__iter__": "Makes the object iterable.",
    "__eq__": "Defines when two objects are equal.", "__lt__": "Defines the less-than ordering.",
    "__getitem__": "Defines item access with [].", "__call__": "Makes the object callable.", "initialize": "Initializes a new instance.",
    "__enter__": "Runs when a with block starts.", "__exit__": "Runs when a with block ends.",
    "main": "Program entry point.", "toString": "Returns the text form of the object.",
}
_VERBS = {
    "get": "Gets", "set": "Sets", "add": "Adds", "remove": "Removes", "delete": "Deletes", "create": "Creates",
    "make": "Makes", "build": "Builds", "load": "Loads", "read": "Reads", "write": "Writes", "parse": "Parses",
    "validate": "Validates", "check": "Checks", "compute": "Computes", "calculate": "Calculates", "calc": "Calculates",
    "find": "Finds", "search": "Searches for", "sort": "Sorts", "init": "Initializes", "initialize": "Initializes",
    "initialise": "Initializes", "update": "Updates", "handle": "Handles", "run": "Runs", "render": "Renders",
    "print": "Prints", "show": "Shows", "display": "Displays", "send": "Sends", "fetch": "Fetches", "save": "Saves",
    "push": "Pushes", "pop": "Pops", "peek": "Peeks at", "insert": "Inserts", "enqueue": "Enqueues",
    "dequeue": "Dequeues", "convert": "Converts", "extract": "Extracts", "clean": "Cleans", "split": "Splits",
    "merge": "Merges", "count": "Counts", "filter": "Filters", "apply": "Applies", "process": "Processes",
    "summarize": "Summarizes", "start": "Starts", "stop": "Stops", "open": "Opens", "close": "Closes",
    "connect": "Connects", "reset": "Resets", "clear": "Clears", "copy": "Copies", "format": "Formats",
    "test": "Tests", "draw": "Draws", "log": "Logs", "register": "Registers", "generate": "Generates",
    "normalize": "Normalizes", "encode": "Encodes", "decode": "Decodes", "rank": "Ranks", "select": "Selects",
    "tokenize": "Tokenizes", "compare": "Compares", "swap": "Swaps", "traverse": "Traverses", "visit": "Visits",
    "sift": "Sifts", "download": "Downloads", "upload": "Uploads", "login": "Logs in", "logout": "Logs out",
    "scan": "Scans", "list": "Lists", "put": "Puts", "take": "Takes", "init_": "Initializes", "reverse": "Reverses",
    "append": "Appends", "contains": "Checks whether it contains", "toggle": "Toggles", "setup": "Sets up",
    "execute": "Executes", "evaluate": "Evaluates", "transform": "Transforms", "serialize": "Serializes",
    "deserialize": "Deserializes", "dump": "Dumps", "export": "Exports", "import": "Imports", "plot": "Plots",
    "train": "Trains", "predict": "Predicts", "fit": "Fits", "listen": "Listens for", "emit": "Emits",
    "bind": "Binds", "attach": "Attaches", "detach": "Detaches", "wrap": "Wraps", "step": "Performs a step of",
}


def _describe_function(name, owner):
    if name in _SPECIAL:
        return _SPECIAL[name]
    if owner and name == owner:
        return "Initializes a new " + " ".join(_words(owner)) + "."
    words = _words(name)
    if not words:
        return "Helper function."
    first, rest = words[0], " ".join(words[1:])
    if first in ("is", "has", "can", "should") and rest:
        link = {"is": "it is", "has": "it has", "can": "it can", "should": "it should"}[first]
        return f"Checks whether {link} {rest}."
    if first == "to" and rest:
        return f"Converts the value to {rest}."
    if first == "from" and rest:
        return f"Creates a value from {rest}."
    if first in _VERBS:
        return f"{_VERBS[first]} {rest}.".replace(" .", ".") if rest else f"{_VERBS[first]} the data."
    return "Implements the " + " ".join(words) + " logic."


def _describe_class(name, kind, methods, bases):
    n = len(methods)
    kind = "an " + kind if kind[0] in "aeiou" else "a " + kind
    shown = ", ".join(methods[:4]) + (" and more" if n > 4 else "")
    base = f" that extends {bases}" if bases else ""
    if n == 0:
        return f"{kind[0].upper() + kind[1:]}{base} with no methods, used to hold data or to be extended."
    return f"{kind[0].upper() + kind[1:]}{base} with {n} method{'s' if n != 1 else ''}: {shown}."


# ---------------------------------------------------------------------------
# step 2: parsers
# ---------------------------------------------------------------------------
def _function(name, owner, line, end_line, params, doc, body, calls=None, complexity=None):
    calls, plain = calls if calls is not None else _calls_in(body)
    return {
        "name": name, "owner": owner, "line": line, "end_line": end_line,
        "lines": max(1, end_line - line + 1), "params": params, "doc": doc or "",
        "calls": calls, "plain_calls": plain,
        "complexity": complexity if complexity is not None else _complexity(body),
    }


def _class(name, kind, line, end_line, bases, doc):
    return {"name": name, "kind": kind, "line": line, "end_line": end_line, "bases": bases, "doc": doc or ""}


# ---- Python (ast) ----------------------------------------------------------
_MATCH_CASE = getattr(ast, "match_case", None)


def _py_complexity(node):
    c = 1
    for n in ast.walk(node):
        if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)):
            c += 1
        elif isinstance(n, ast.BoolOp):
            c += len(n.values) - 1
        elif isinstance(n, ast.comprehension):
            c += 1 + len(n.ifs)
        elif _MATCH_CASE is not None and isinstance(n, _MATCH_CASE):
            c += 1
    return c


def _py_text(node):
    try:
        return ast.unparse(node)
    except Exception:
        return getattr(node, "id", None) or getattr(node, "attr", None) or "?"


def _py_params(node, owner):
    a = node.args
    names = [x.arg for x in list(getattr(a, "posonlyargs", [])) + list(a.args)]
    if a.vararg:
        names.append("*" + a.vararg.arg)
    names += [x.arg for x in a.kwonlyargs]
    if a.kwarg:
        names.append("**" + a.kwarg.arg)
    if owner and names and names[0] in ("self", "cls"):
        names = names[1:]
    return names


def _py_calls(node):
    seen, plain = [], set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if not name:
                continue
            if name not in seen:
                seen.append(name)
            if isinstance(f, ast.Name) or (isinstance(f.value, ast.Name) and f.value.id in _SELF_NAMES):
                plain.add(name)
    return seen, plain


def _py_child_bodies(node):
    for field in ("body", "orelse", "finalbody"):
        part = getattr(node, field, None)
        if isinstance(part, list):
            yield part
    for h in getattr(node, "handlers", []):
        yield h.body


def _is_main_check(test):
    return (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == "__name__")


def _parse_python_ast(code):
    tree = ast.parse(code)
    funcs, classes, imports = [], [], []
    entry = False

    def visit(body, owner):
        nonlocal entry
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs.append(_function(
                    node.name, owner, node.lineno, getattr(node, "end_lineno", node.lineno),
                    _py_params(node, owner), ast.get_docstring(node), "",
                    calls=_py_calls(node), complexity=_py_complexity(node)))
            elif isinstance(node, ast.ClassDef):
                bases = ", ".join(_py_text(b) for b in node.bases)
                kind = "class"
                if any("dataclass" in _py_text(d) for d in node.decorator_list):
                    kind = "dataclass"
                elif any(w in bases for w in ("Error", "Exception")):
                    kind = "exception class"
                classes.append(_class(node.name, kind, node.lineno, getattr(node, "end_lineno", node.lineno),
                                      bases, ast.get_docstring(node)))
                visit(node.body, node.name)
            elif isinstance(node, ast.If) and owner is None and _is_main_check(node.test):
                entry = True
            if isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
                for sub in _py_child_bodies(node):
                    visit(sub, owner)

    visit(tree.body, None)
    for node in sorted((n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))), key=lambda n: n.lineno):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else ["." * node.level + (node.module or "")]
        imports.extend(n for n in names if n and n not in imports)
    return {"functions": funcs, "classes": classes, "imports": imports, "module_doc": ast.get_docstring(tree) or "",
            "entry": "the __main__ block" if entry else ""}


# ---- indentation based (Python fallback, Ruby) ------------------------------
def _indent(s):
    return len(s) - len(s.lstrip(" \t"))


def _parse_indented(clean, lang, comment_text, comment_only):
    lines = clean.split("\n")
    funcs, classes = [], []
    if lang == "python":
        fn_re = re.compile(r"^([ \t]*)(?:async[ \t]+)?def[ \t]+(\w+)[ \t]*\(([^)]*)\)?")
        cls_re = re.compile(r"^([ \t]*)class[ \t]+(\w+)[ \t]*(?:\(([^)]*)\))?")
    else:
        fn_re = re.compile(r"^([ \t]*)def[ \t]+(?:self\.)?([A-Za-z_]\w*[?!=]?)[ \t]*(?:\(([^)]*)\))?")
        cls_re = re.compile(r"^([ \t]*)(class|module)[ \t]+([A-Z]\w*(?:::\w+)*)(?:[ \t]*<[ \t]*([\w:]+))?")

    def end_of(k, indent):
        last = k
        for j in range(k + 1, len(lines)):
            s = lines[j]
            if not s.strip():
                continue
            if lang == "ruby":
                if s.strip().startswith("end") and _indent(s) == indent:
                    return j
                last = j
            elif _indent(s) <= indent:
                break
            else:
                last = j
        return last

    for k, text in enumerate(lines):
        m = fn_re.match(text)
        if m:
            e = end_of(k, len(m.group(1)))
            funcs.append(_function(m.group(2), None, k + 1, e + 1, _params(m.group(3), lang),
                                   _leading_comment(k + 1, comment_text, comment_only, lines), "\n".join(lines[k + 1:e + 1])))
            continue
        m = cls_re.match(text)
        if m:
            e = end_of(k, len(m.group(1)))
            if lang == "python":
                name, kind, bases = m.group(2), "class", (m.group(3) or "").strip()
            else:
                name, kind, bases = m.group(3), m.group(2), (m.group(4) or "")
            classes.append(_class(name, kind, k + 1, e + 1, bases,
                                  _leading_comment(k + 1, comment_text, comment_only, lines)))
    return funcs, classes


# ---- brace languages -------------------------------------------------------
_MODS = (r"(?:(?:public|private|protected|internal|static|final|abstract|synchronized|override|virtual|async|sealed|"
         r"native|default|unsafe|extern|partial|new|readonly)\s+)*")
_ANNOT = r"(?:@\w+(?:\([^)]*\))?\s+)*"

_JS_FUNC = re.compile(r"(?<![\w$.])function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(?:<[^>(]*>)?\s*\(([^)]*)\)")
_JS_ARROW = re.compile(
    r"^[ \t]*(?:export\s+)?(?:default\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=\s*"
    r"(?:async\s+)?(?:function\b\s*\*?\s*[\w$]*\s*\(([^)]*)\)|\(([^)]*)\)\s*(?::\s*[^=\n{]+?)?\s*=>|([A-Za-z_$][\w$]*)\s*=>)",
    re.M)
_JS_METHOD = re.compile(
    r"^[ \t]*(?:(?:public|private|protected|static|async|readonly|override|abstract|get|set)\s+)*\*?\s*"
    r"([A-Za-z_$#][\w$]*)\s*(?:<[^>(]*>)?\s*\(([^)]*)\)\s*(?::\s*[^{;=\n]+?)?\s*\{", re.M)
_JS_CLASS = re.compile(
    r"^[ \t]*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)(?:\s*<[^{]*?>)?"
    r"(?:\s+extends\s+([A-Za-z_$][\w$.]*))?[^{;]*\{", re.M)
_PHP_CLASS = re.compile(
    r"^[ \t]*(?:final\s+|abstract\s+)?(class|interface|trait)\s+([A-Za-z_]\w*)(?:\s+extends\s+([\w\\]+))?[^{;]*\{", re.M)

_JAVA_CLASS = re.compile(
    r"^[ \t]*" + _ANNOT + _MODS + r"(class|interface|enum|record|struct)\s+([A-Za-z_]\w*)(?:\s*<[^{(]*?>)?"
    r"(?:\s*\([^)]*\))?(?:\s*(?:extends|implements|:)\s*([^{]+?))?\s*(?:where\s+[^{]+)?\{", re.M)
_JAVA_METHOD = re.compile(
    r"^[ \t]*" + _ANNOT + _MODS + r"(?:<[^>()]+>\s+)?([A-Za-z_][\w<>\[\],.? ]*?)[ \t]+([A-Za-z_]\w*)\s*\(([^)]*)\)"
    r"\s*(?:throws\s+[\w., ]+)?\s*(?:where\s+[^{]+)?\{", re.M)

_C_FUNC = re.compile(
    r"^[ \t]*(?:(?:static|inline|extern|virtual|constexpr|friend|explicit)\s+)*([A-Za-z_][\w:<>,*&~ \t]*?)[ \t*&]+"
    r"([A-Za-z_~][\w:~]*)[ \t]*\(([^;{}]*?)\)[ \t]*(?:const)?[ \t]*(?:noexcept)?[ \t]*(?:override|final)?[ \t]*"
    r"(?:->[^{;]+)?(?:[ \t]*:[^{;]*?)?\s*\{", re.M)
_C_CLASS = re.compile(r"^[ \t]*(?:typedef\s+)?(class|struct)\s+([A-Za-z_]\w*)(?:\s*(?:final)?\s*:\s*([^{]+?))?\s*\{", re.M)

_GO_FUNC = re.compile(
    r"^func\s+(?:\(\s*(?:\w+\s+)?\*?\s*(\w+)(?:\[[^\]]*\])?\s*\)\s*)?([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\(([^)]*)\)", re.M)
_GO_TYPE = re.compile(r"^type\s+([A-Za-z_]\w*)\s+(struct|interface)\s*\{", re.M)

_RS_FN = re.compile(
    r"^[ \t]*(?:pub(?:\([^)]*\))?\s+)?(?:default\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+([A-Za-z_]\w*)\s*"
    r"(?:<[^>]*>)?\s*\(([^)]*)\)", re.M)
_RS_TYPE = re.compile(r"^[ \t]*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait|union)\s+([A-Za-z_]\w*)", re.M)
_RS_IMPL = re.compile(r"^[ \t]*(?:unsafe\s+)?impl(?:<[^>]*>)?\s+(?:[\w:<>, ]+?\s+for\s+)?([A-Za-z_]\w*)[^{;]*\{", re.M)

_NOT_METHOD_NAMES = {"if", "for", "while", "switch", "catch", "function", "return", "else", "do", "try", "with",
                     "synchronized", "foreach", "using", "lock", "new", "sizeof", "super", "this", "when", "elseif"}
_NOT_TYPES = {"return", "new", "else", "throw", "case", "using", "await", "delete", "typedef", "goto", "yield", "in"}


def _brace_pairs(clean):
    pairs, stack = {}, []
    for m in re.finditer(r"[{}]", clean):
        if m.group() == "{":
            stack.append(m.start())
        elif stack:
            pairs[stack.pop()] = m.start()
    return pairs


def _leading_comment(line, comment_text, comment_only, lines):
    """The comment block directly above a definition (skipping @annotations and [attributes])."""
    i = line - 1
    while i >= 1:
        s = lines[i - 1].strip()
        if s.startswith(("@", "#[")) or (s.startswith("[") and s.endswith("]")):
            i -= 1
        else:
            break
    parts = []
    while i >= 1 and i in comment_only:
        parts.append(comment_text.get(i, ""))
        i -= 1
    parts.reverse()
    return " ".join(p for p in parts if p and not p.startswith("@"))


def _parse_braces(clean, lang, comment_text, comment_only):
    lines = clean.split("\n")
    starts = [0] + [m.end() for m in re.finditer("\n", clean)]
    pairs = _brace_pairs(clean)

    def line_of(off):
        return bisect_right(starts, off)

    def doc_at(line):
        return _leading_comment(line, comment_text, comment_only, lines)

    def body_after(pos):
        """(open, close) of the first {...} block after pos, or None for a declaration without a body."""
        for m in re.finditer(r"[{;]", clean[pos:pos + 4000]):
            off = pos + m.start()
            if m.group() == ";":
                return None
            close = pairs.get(off)
            if close is None:
                return None
            tail = clean[close + 1:clean.find("\n", close) if clean.find("\n", close) != -1 else len(clean)]
            if not clean[off + 1:close].strip() and "{" in tail:      # the {} of `interface{}` etc.
                continue
            return off, close
        return None

    funcs, classes, impls = [], [], []     # impls: (start_line, end_line, type name) for Rust `impl X {`

    def add_func(name, owner, off, params, open_close, lang_for_params=None, expr_end=None):
        line = line_of(off)
        if open_close:
            body = clean[open_close[0]:open_close[1] + 1]
            end_line = line_of(open_close[1])
        elif expr_end is not None:
            body = clean[off:expr_end]
            end_line = line_of(max(off, expr_end - 1))
        else:
            return
        funcs.append(_function(name, owner, line, end_line, _params(params, lang_for_params or lang), doc_at(line), body))

    def add_class(name, kind, m, bases=""):
        open_off = m.end() - 1
        end_line = line_of(pairs[open_off]) if open_off in pairs else line_of(m.start())
        line = line_of(m.start())
        classes.append(_class(name, kind, line, end_line, re.sub(r"\s+", " ", (bases or "").strip())[:60], doc_at(line)))

    if lang in ("javascript", "typescript", "php"):
        class_ranges = []
        if lang == "php":
            for m in _PHP_CLASS.finditer(clean):
                add_class(m.group(2), m.group(1), m, m.group(3))
                class_ranges.append((m.end() - 1, pairs.get(m.end() - 1)))
        else:
            for m in _JS_CLASS.finditer(clean):
                add_class(m.group(1), "class", m, m.group(2))
                class_ranges.append((m.end() - 1, pairs.get(m.end() - 1)))
        for m in _JS_FUNC.finditer(clean):
            add_func(m.group(1), None, m.start(), m.group(2), body_after(m.end()))
        if lang != "php":
            for m in _JS_ARROW.finditer(clean):
                if m.group(2) is not None:                         # const f = function (...) { ... }
                    add_func(m.group(1), None, m.start(), m.group(2), body_after(m.end()))
                    continue
                params = m.group(3) if m.group(3) is not None else m.group(4)
                if clean[m.end():].lstrip().startswith("{"):       # const f = (...) => { ... }
                    o = clean.index("{", m.end())
                    add_func(m.group(1), None, m.start(), params, (o, pairs[o]) if o in pairs else None)
                else:                                              # const f = (...) => expression
                    stop = [p for p in (clean.find(";", m.end()), clean.find("\n", m.end())) if p != -1]
                    add_func(m.group(1), None, m.start(), params, None, expr_end=min(stop) if stop else len(clean))
            for (o, c) in class_ranges:
                if c is None:
                    continue
                for m in _JS_METHOD.finditer(clean, o + 1, c):
                    if m.group(1) in _NOT_METHOD_NAMES:
                        continue
                    add_func(m.group(1), None, m.start(), m.group(2), (m.end() - 1, pairs.get(m.end() - 1)))
    elif lang in ("java", "csharp"):
        for m in _JAVA_CLASS.finditer(clean):
            add_class(m.group(2), m.group(1), m, m.group(3))
        class_names = {c["name"] for c in classes}
        for m in _JAVA_METHOD.finditer(clean):
            rtype, name = m.group(1).strip(), m.group(2)
            if name in _NOT_METHOD_NAMES or rtype.split()[0] in _NOT_TYPES or name in class_names:
                continue
            add_func(name, None, m.start(), m.group(3), (m.end() - 1, pairs.get(m.end() - 1)))
        for c in classes:
            ctor = re.compile(r"^[ \t]*" + _ANNOT + _MODS + re.escape(c["name"]) + r"\s*\(([^)]*)\)\s*(?:throws[^{]*)?\{", re.M)
            for m in ctor.finditer(clean):
                add_func("constructor", None, m.start(), m.group(1), (m.end() - 1, pairs.get(m.end() - 1)))
    elif lang in ("c", "cpp"):
        for m in _C_CLASS.finditer(clean):
            add_class(m.group(2), m.group(1), m, m.group(3))
        for m in _C_FUNC.finditer(clean):
            rtype, name = m.group(1).strip(), m.group(2)
            if name in _NOT_METHOD_NAMES or rtype.split()[0] in _NOT_TYPES or name.startswith("~"):
                continue
            owner = None
            if "::" in name:
                owner, name = name.rsplit("::", 1)[0].split("::")[-1], name.rsplit("::", 1)[1]
            add_func(name, owner, m.start(), m.group(3), (m.end() - 1, pairs.get(m.end() - 1)))
    elif lang == "go":
        for m in _GO_TYPE.finditer(clean):
            add_class(m.group(1), m.group(2), m)
        for m in _GO_FUNC.finditer(clean):
            add_func(m.group(2), m.group(1), m.start(), m.group(3), body_after(m.end()))
    elif lang == "rust":
        for m in _RS_TYPE.finditer(clean):
            semi, brace = clean.find(";", m.end()), clean.find("{", m.end())
            end_line = line_of(pairs[brace]) if brace != -1 and (semi == -1 or brace < semi) and brace in pairs else line_of(m.start())
            line = line_of(m.start())
            classes.append(_class(m.group(2), m.group(1), line, end_line, "", doc_at(line)))
        for m in _RS_IMPL.finditer(clean):
            close = pairs.get(m.end() - 1)
            if close is not None:
                impls.append((line_of(m.start()), line_of(close), m.group(1)))
        for m in _RS_FN.finditer(clean):
            add_func(m.group(1), None, m.start(), m.group(2), body_after(m.end()))

    # who owns each function? Go and C++ say it in the signature, the rest is decided by position
    ranges = [(c["line"], c["end_line"], c["name"]) for c in classes] + impls
    seen = set()
    unique = []
    for f in funcs:
        key = (f["name"], f["line"])
        if key in seen:
            continue
        seen.add(key)
        if f["owner"] is None:
            inside = [r for r in ranges if r[0] < f["line"] <= r[1]]
            if inside:
                f["owner"] = max(inside, key=lambda r: r[0])[2]
        unique.append(f)
    unique.sort(key=lambda f: f["line"])
    return unique, classes


# ---- imports ---------------------------------------------------------------
def _imports(code, clean, lang):
    found = []
    orig, cl = code.split("\n"), clean.split("\n")

    def add(x):
        x = x.strip()
        if x and x not in found:
            found.append(x)

    for k, text in enumerate(cl):
        s = text.strip()
        if not s:
            continue
        o = orig[k]
        if lang == "python":
            m = re.match(r"\s*from\s+(\.*[\w.]*)\s+import\b", o)
            if m and s.startswith("from"):
                add(m.group(1))
            elif s.startswith("import "):
                for part in o.strip()[7:].split(","):
                    add(part.split(" as ")[0].split("#")[0])
        elif lang in ("javascript", "typescript"):
            for m in re.finditer(r"\bfrom\s*['\"]([^'\"]+)['\"]|^\s*import\s*['\"]([^'\"]+)['\"]|\brequire\(\s*['\"]([^'\"]+)['\"]\s*\)", o):
                if s.startswith(("import", "export", "const", "let", "var")) or "require" in s:
                    add(m.group(1) or m.group(2) or m.group(3))
        elif lang == "java":
            m = re.match(r"\s*import\s+(?:static\s+)?([\w.*]+)\s*;", o)
            if m and s.startswith("import"):
                add(m.group(1))
        elif lang == "csharp":
            m = re.match(r"\s*using\s+(?:static\s+)?([\w.]+)\s*;", o)
            if m and s.startswith("using"):
                add(m.group(1))
        elif lang in ("c", "cpp"):
            m = re.match(r"\s*#\s*include\s*[<\"]([^>\"]+)[>\"]", o)
            if m:
                add(m.group(1))
        elif lang == "rust":
            m = re.match(r"\s*(?:pub\s+)?(?:use|extern\s+crate)\s+([\w:]+)", o)
            if m and not s.startswith("//"):
                add(m.group(1))
        elif lang == "php":
            m = re.match(r"\s*use\s+([\w\\]+)", o)
            if m and s.startswith("use"):
                add(m.group(1))
            for m in re.finditer(r"\b(?:require|include)(?:_once)?\s*\(?\s*['\"]([^'\"]+)['\"]", o):
                add(m.group(1))
        elif lang == "ruby":
            m = re.match(r"\s*require(?:_relative)?\s+['\"]([^'\"]+)['\"]", o)
            if m:
                add(m.group(1))
        elif lang == "go":
            m = re.match(r"\s*import\s+(?:[\w.]+\s+)?\"([^\"]+)\"", o)
            if m and s.startswith("import"):
                add(m.group(1))
    if lang == "go":
        for m in re.finditer(r"^import\s*\(", clean, flags=re.M):
            end = clean.find(")", m.end())
            for q in re.finditer(r"\"([^\"\n]+)\"", code[m.end():end if end != -1 else len(code)]):
                add(q.group(1))
    return found


# ---------------------------------------------------------------------------
# step 6: key terms
# ---------------------------------------------------------------------------
_CODE_WORDS = set("""
self cls this def return import from const let var function class new null none true false void public private
protected static final string int integer float double char long short byte bool boolean array list dict map set
object type name value data item items index key keys val result temp tmp args kwargs argv argc main std cout
endl printf println print console util utils java lang system out else elif elsif while for try except catch
throw raise with assert lambda yield async await func struct enum interface extends implements package namespace
using include define typedef pub impl trait mod crate fmt err error ok nil end begin then
len sub range append join strip split enumerate isinstance sorted str repr open
""".split())


def _key_terms(clean, comment_text, k):
    token_lists = []
    for text in clean.split("\n"):
        words = []
        for ident in re.findall(r"[A-Za-z_$][\w$]*", text):
            words += [w for w in _words(ident) if w not in _CODE_WORDS]
        if words:
            token_lists.append(words)
    for text in comment_text.values():
        words = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in _CODE_WORDS]
        if words:
            token_lists.append(words)
    return extract_keywords(token_lists, k)


# ---------------------------------------------------------------------------
# steps 3-5 and 7: graph, ranking, description
# ---------------------------------------------------------------------------
def _qualified(f):
    return f["owner"] + "." + f["name"] if f["owner"] else f["name"]


def _plural(n, word):
    if n == 1:
        return f"{n} {word}"
    return f"{n} {word}es" if word.endswith("s") else f"{n} {word}s"


def _names(items, limit=3):
    """a, b and c   |   a, b, c and 2 more"""
    items = list(items)
    shown = items[:limit]
    if len(items) > limit:
        return ", ".join(shown) + f" and {len(items) - limit} more"
    return ", ".join(shown[:-1]) + (" and " if len(shown) > 1 else "") + (shown[-1] if shown else "")


def _call_graph(funcs):
    by_name = {}
    for idx, f in enumerate(funcs):
        by_name.setdefault(f["name"], []).append(idx)
        if f["owner"] and f["name"] in ("__init__", "constructor"):
            by_name.setdefault(f["owner"], []).append(idx)          # Foo() runs Foo.__init__
    weights = {}
    for idx, f in enumerate(funcs):
        f["internal_calls"] = []
        for called in f["calls"]:
            candidates = by_name.get(called, [])
            if len(candidates) > 1:
                candidates = [j for j in candidates if funcs[j]["owner"] == f["owner"]][:1]
            if not candidates:
                continue
            j = candidates[0]
            if j == idx:
                if called in f["plain_calls"]:
                    f["recursive"] = True
                continue
            f["internal_calls"].append(_qualified(funcs[j]))
            key = (min(idx, j), max(idx, j))
            weights[key] = weights.get(key, 0) + 1
    graph = Graph(len(funcs))
    for (u, v), w in weights.items():
        graph.add_edge(u, v, float(w))
    return graph


def _header_comment(comment_text, comment_only, clean):
    lines = clean.split("\n")
    parts, i = [], 1
    while i <= len(lines) and (i in comment_only or not lines[i - 1].strip()):
        if i in comment_only:
            parts.append(comment_text.get(i, ""))
        elif parts:
            break
        i += 1
    if not parts or parts[0].lower().startswith(("!/", "-*-", "copyright", "license", "spdx", "@")):
        return ""
    return " ".join(p for p in parts if p)


_CLASS_KINDS = ("class", "dataclass", "exception class")


def _describe_all(meta, funcs, classes, central, basis):
    lang, total = meta["language"], meta["lines"]
    nf, nc = len(funcs), len(classes)
    parts = []
    if nc:
        parts.append(_plural(nc, "class" if all(c["kind"] in _CLASS_KINDS for c in classes) else "type"))
    if nf:
        parts.append(_plural(nf, "function") + (" and methods" if any(f["owner"] for f in funcs) and nf > 1 else ""))
    contents = " and ".join(parts) if parts else "no functions or classes"
    sentences = [f"This is a {lang} file of {total:,} lines ({meta['code_lines']:,} of code, "
                 f"{meta['comment_lines']:,} of comments) that defines {contents}."]
    purpose = _first_sentence(meta["module_doc"])
    if purpose:
        sentences.append("The file's own description: " + purpose)
    if meta["imports"]:
        sentences.append(f"It depends on {_plural(len(meta['imports']), 'module')}: {_names(meta['imports'], 4)}.")
    if classes:
        ranked = sorted(classes, key=lambda c: (-len(c["methods"]), c["line"]))
        shown = [f"{c['name']} ({_plural(len(c['methods']), 'method')})" for c in ranked[:3]]
        label = "class" if all(c["kind"] in _CLASS_KINDS for c in classes) else "type"
        sentences.append(f"Main {label}{'' if len(classes) == 1 else 'es' if label == 'class' else 's'}: "
                         + ", ".join(shown) + (f" and {len(ranked) - 3} more." if len(ranked) > 3 else "."))
    if central and basis == "call graph":
        sentences.append(f"The most central functions in the call graph are {_names([_qualified(f) for f in central], 3)}; "
                         "the other functions are connected to them most often.")
    elif central:
        sentences.append(f"The longest functions are {_names([_qualified(f) for f in central], 3)}.")
    if meta["entry"]:
        sentences.append(f"It can be run directly: execution starts at {meta['entry']}.")
    if funcs:
        worst = max(funcs, key=lambda f: (f["complexity"], f["lines"]))
        if worst["complexity"] <= 3:
            sentences.append(f"All functions are short and simple (highest complexity {worst['complexity']}).")
        else:
            level = "moderate" if worst["complexity"] <= 10 else "high"
            sentences.append(f"The most complex function is {_qualified(worst)} ({level} complexity {worst['complexity']}, "
                             f"{_plural(worst['lines'], 'line')}).")
        documented = sum(1 for f in funcs if f["doc"])
        sentences.append(f"{documented} of {_plural(nf, 'function')} {'is' if documented == 1 else 'are'} documented with a "
                         "docstring or an explaining comment." if documented
                         else "None of the functions has a docstring or an explaining comment.")
        recursive = [_qualified(f) for f in funcs if f.get("recursive")]
        if recursive:
            sentences.append(f"Recursive functions: {_names(recursive, 4)}.")
    elif not nc:
        sentences.append("No function or class definitions were found, so this looks like a script or a configuration file.")
    return sentences


def summarize_code(code, language="auto", filename="", num_keywords=10):
    """Analyse source code and return a summary dict (see the keys at the bottom)."""
    code = (code or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    if not code.strip():
        raise ValueError("No code yet. Paste some code, then press Summarize.")
    if len(code) > MAX_CODE_CHARS:
        raise ValueError(f"This code has {len(code):,} characters. The online version handles up to {MAX_CODE_CHARS:,}. "
                         "Try one file or one part at a time, or run the app locally.")
    lang = detect_language(code, filename, language)
    clean, comment_text, touched = _scan(code, lang)
    lines = clean.split("\n")
    comment_only = {ln for ln in touched if ln <= len(lines) and not lines[ln - 1].strip()}
    blank = sum(1 for original in code.split("\n") if not original.strip())
    total = len(code.split("\n"))
    notes = []

    parsed = None
    if lang == "python":
        try:
            parsed = _parse_python_ast(code)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
            where = f" on line {e.lineno}" if getattr(e, "lineno", None) else ""
            problem = f"a syntax error{where}" if isinstance(e, SyntaxError) else "a structure that could not be parsed"
            notes.append(f"This Python code has {problem}, so it was analysed with the simpler "
                         "text-based parser. The result may be less exact.")
    if parsed is None:
        if lang in ("python", "ruby"):
            funcs, classes = _parse_indented(clean, lang, comment_text, comment_only)
        else:
            funcs, classes = _parse_braces(clean, lang, comment_text, comment_only)
        parsed = {"functions": funcs, "classes": classes, "module_doc": "", "entry": ""}
        if lang in ("python", "ruby"):
            for f in funcs:                                         # the innermost class around a function owns it
                inside = [c for c in classes if c["line"] < f["line"] <= c["end_line"]]
                if inside:
                    f["owner"] = max(inside, key=lambda c: c["line"])["name"]
        if lang in ("go", "c", "cpp", "rust", "java", "csharp"):
            if any(f["name"] == "main" and not f["owner"] for f in funcs):
                parsed["entry"] = "main()"
    if "imports" not in parsed:
        parsed["imports"] = _imports(code, clean, lang)
    if not parsed["module_doc"]:
        parsed["module_doc"] = _header_comment(comment_text, comment_only, clean)

    funcs, classes = parsed["functions"], parsed["classes"]
    for c in classes:
        c["methods"] = [f["name"] for f in funcs if f["owner"] == c["name"]]
    for f in funcs:
        f["recursive"] = False
        f["description"] = _first_sentence(f["doc"]) or _describe_function(f["name"], f["owner"])
    for c in classes:
        c["description"] = _first_sentence(c["doc"]) or _describe_class(c["name"], c["kind"], c["methods"], c["bases"])

    # call graph + TextRank + heap
    edges, ranking, central, basis = 0, [], [], "call graph"
    if funcs and len(funcs) <= MAX_RANK_NODES:
        graph = _call_graph(funcs)
        edges = graph.edge_count()
        if edges:
            scores = textrank(graph)
            best = top_k(((scores[i], i) for i in range(len(funcs))), min(5, len(funcs)))
            ranking = [(funcs[i], s) for s, i in best]
    else:
        for f in funcs:
            f["internal_calls"] = []
    if not ranking and funcs:
        basis = "length"
        best = top_k(((f["lines"], i) for i, f in enumerate(funcs)), min(5, len(funcs)))
        ranking = [(funcs[i], float(s)) for s, i in best]
    central = [f for f, _ in ranking[:3]]

    code_lines = max(0, total - blank - len(comment_only))
    meta = {"language": LANGUAGES[lang], "lines": total, "code_lines": code_lines,
            "comment_lines": len(comment_only), "blank_lines": blank, "imports": parsed["imports"],
            "module_doc": parsed["module_doc"], "entry": parsed["entry"]}
    summary = _describe_all(meta, funcs, classes, central, basis)
    keywords = _key_terms(clean, comment_text, max(1, min(30, int(num_keywords))))

    return {
        "language": LANGUAGES[lang], "lines": total, "code_lines": code_lines,
        "comment_lines": len(comment_only), "blank_lines": blank,
        "summary": summary, "notes": notes,
        "keywords": [{"word": w, "count": c} for w, c in keywords],
        "imports": parsed["imports"][:MAX_IMPORTS_SHOWN], "num_imports": len(parsed["imports"]),
        "classes": [{"name": c["name"], "kind": c["kind"], "line": c["line"], "bases": c["bases"],
                     "methods": c["methods"], "description": c["description"]} for c in classes[:MAX_CLASSES_SHOWN]],
        "num_classes": len(classes),
        "functions": [{"name": _qualified(f), "line": f["line"], "lines": f["lines"], "params": f["params"],
                       "complexity": f["complexity"], "calls": f["internal_calls"][:6],
                       "description": f["description"]} for f in funcs[:MAX_FUNCTIONS_SHOWN]],
        "num_functions": len(funcs), "num_edges": edges,
        "ranking": [{"name": _qualified(f), "score": round(s, 6)} for f, s in ranking],
        "ranking_basis": basis,
    }
