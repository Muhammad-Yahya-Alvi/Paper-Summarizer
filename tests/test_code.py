"""Tests for the code summarizer (paper_summarizer/codesummary.py) and POST /api/summarize-code."""
from pathlib import Path

import pytest

import app as web
from paper_summarizer import summarize_code
from paper_summarizer.codesummary import MAX_CODE_CHARS, detect_language

ROOT = Path(__file__).resolve().parent.parent

PY = '''"""Shopping helpers."""
import math
from os import path


class Cart:
    """A shopping cart."""

    def __init__(self, tax):
        self.tax = tax
        self.items = []

    def add(self, item, qty=1):
        if qty > 0 and item:
            self.items.append((item, qty))

    def total(self):
        return round(sum(p * q for p, q in self.items) * (1 + self.tax), 2)


def fact(n):
    return 1 if n < 2 else n * fact(n - 1)


def main():
    cart = Cart(0.1)
    cart.add("pen")
    print(cart.total(), fact(3))


if __name__ == "__main__":
    main()
'''

SAMPLES = {
    "javascript": ("const add = (a, b) => a + b;\nfunction run(x) {\n  return add(x, 1);\n}\nclass Box {\n  open(a) { return run(a); }\n}\n",
                   {"add", "run", "Box.open"}, {"Box"}),
    "typescript": ("import { A } from './a';\nexport class Cart {\n  add(item: string): void { if (item) { this.log(item); } }\n"
                   "  private log(s: string) { console.log(s); }\n}\nexport const f = (n: number): number => n * 2;\n",
                   {"Cart.add", "Cart.log", "f"}, {"Cart"}),
    "java": ("import java.util.List;\npublic class Account {\n  private int balance;\n  public Account(int b) { balance = b; }\n"
             "  public void deposit(int a) {\n    if (a > 0) { balance += a; }\n  }\n  public static void main(String[] args) {\n"
             "    new Account(1).deposit(2);\n  }\n}\n",
             {"Account.constructor", "Account.deposit", "Account.main"}, {"Account"}),
    "csharp": ("using System;\nnamespace N {\n  public class User {\n    public string Greet(string who, int n) {\n      return who;\n    }\n  }\n}\n",
               {"User.Greet"}, {"User"}),
    "c": ('#include <stdio.h>\nint add(int a, int b) {\n  return a + b;\n}\nint main(void) {\n  printf("%d", add(1, 2));\n  return 0;\n}\n',
          {"add", "main"}, set()),
    "cpp": ("#include <iostream>\nclass Stack {\npublic:\n  void push(int v) { n++; }\n  int pop();\n  int n;\n};\nint Stack::pop() {\n  return n--;\n}\n"
            "int main() {\n  Stack s;\n  s.push(1);\n  return s.pop();\n}\n",
            {"Stack.push", "Stack.pop", "main"}, {"Stack"}),
    "go": ('package main\nimport "fmt"\ntype P struct {\n  X int\n}\nfunc (p P) Add(q P) P {\n  return P{p.X + q.X}\n}\nfunc main() {\n  fmt.Println(P{1}.Add(P{2}))\n}\n',
           {"P.Add", "main"}, {"P"}),
    "rust": ("use std::fmt;\npub struct C { n: u32 }\nimpl C {\n  pub fn new() -> Self { C { n: 0 } }\n  pub fn inc(&mut self) { self.n += 1; }\n}\nfn main() {\n  let mut c = C::new();\n  c.inc();\n}\n",
             {"C.new", "C.inc", "main"}, {"C"}),
    "php": ("<?php\nclass Svc {\n  public function find($id) {\n    return $id;\n  }\n}\nfunction greet($name) { echo $name; }\n",
            {"Svc.find", "greet"}, {"Svc"}),
    "ruby": ("require 'json'\nclass Greeter\n  def initialize(name)\n    @name = name\n  end\n  def greet\n    puts @name\n  end\nend\n",
             {"Greeter.initialize", "Greeter.greet"}, {"Greeter"}),
}


def names(result, key):
    return {x["name"] for x in result[key]}


# ------------------------------------------------------------------- python
def test_python_structure():
    r = summarize_code(PY)
    assert r["language"] == "Python" and r["notes"] == []
    assert names(r, "functions") == {"Cart.__init__", "Cart.add", "Cart.total", "fact", "main"}
    assert names(r, "classes") == {"Cart"} and r["classes"][0]["methods"] == ["__init__", "add", "total"]
    assert r["imports"] == ["math", "os"]
    assert r["num_functions"] == 5 and r["code_lines"] + r["comment_lines"] + r["blank_lines"] == r["lines"]
    assert any("Shopping helpers" in s for s in r["summary"]) and any("__main__" in s for s in r["summary"])


def test_python_details():
    funcs = {f["name"]: f for f in summarize_code(PY)["functions"]}
    assert funcs["Cart.add"]["params"] == ["item", "qty"]                # self is not listed
    assert funcs["Cart.add"]["complexity"] == 3                          # if + and
    assert funcs["fact"]["complexity"] == 2
    assert funcs["main"]["calls"] == ["Cart.__init__", "Cart.add", "Cart.total", "fact"]
    assert funcs["Cart.__init__"]["description"] == "Initializes a new instance."
    assert funcs["fact"]["description"]                                  # name based, never empty


def test_recursion_is_found_but_obj_method_with_same_name_is_not():
    code = "def pop(self):\n    return self.data.pop()\n\ndef fact(n):\n    return n * fact(n - 1)\n"
    r = summarize_code(code, "python")
    recursive = [s for s in r["summary"] if s.startswith("Recursive")]
    assert recursive == ["Recursive functions: fact."]


def test_call_graph_ranking_uses_textrank_and_heap():
    r = summarize_code(PY)
    assert r["ranking_basis"] == "call graph" and r["num_edges"] >= 4
    assert r["ranking"][0]["name"] in {"main", "Cart.add", "Cart.__init__", "Cart.total"}
    scores = [x["score"] for x in r["ranking"]]
    assert scores == sorted(scores, reverse=True) and len(r["ranking"]) <= 5


def test_ranking_falls_back_to_length_without_calls():
    r = summarize_code("def a():\n    return 1\n\ndef b():\n    x = 1\n    y = 2\n    return x + y\n", "python")
    assert r["ranking_basis"] == "length" and r["ranking"][0]["name"] == "b"


def test_syntax_error_falls_back_to_text_parser():
    r = summarize_code("def broken(a, b)\n    return a +\nclass X:\n    def m(self, y):\n        return y\n", "python")
    assert "syntax error on line 1" in r["notes"][0]
    assert names(r, "functions") == {"broken", "X.m"} and names(r, "classes") == {"X"}


def test_strings_and_comments_are_not_code():
    code = 'def f():\n    # def fake(): pass\n    s = "def also_fake(): pass"\n    return s\n'
    assert names(summarize_code(code, "python"), "functions") == {"f"}
    js = "// function fake() {}\nconst s = 'function fake2() {}';\nfunction real() { return 1; }\n"
    assert names(summarize_code(js, "javascript"), "functions") == {"real"}


# ---------------------------------------------------------- other languages
@pytest.mark.parametrize("lang", sorted(SAMPLES))
def test_languages(lang):
    code, funcs, classes = SAMPLES[lang]
    r = summarize_code(code, lang)
    assert names(r, "functions") == funcs, r["functions"]
    assert names(r, "classes") == classes


def test_imports_are_collected():
    assert summarize_code(SAMPLES["typescript"][0])["imports"] == ["./a"]
    assert summarize_code(SAMPLES["java"][0])["imports"] == ["java.util.List"]
    assert summarize_code(SAMPLES["c"][0])["imports"] == ["stdio.h"]
    assert summarize_code(SAMPLES["go"][0])["imports"] == ["fmt"]
    assert summarize_code(SAMPLES["ruby"][0])["imports"] == ["json"]


def test_entry_point_is_mentioned():
    assert any("main()" in s for s in summarize_code(SAMPLES["c"][0])["summary"])
    assert any("main()" in s for s in summarize_code(SAMPLES["go"][0])["summary"])


# --------------------------------------------------------- detection + limits
def test_language_detection():
    assert detect_language(PY) == "python"
    assert detect_language("x", filename="Main.java") == "java"
    assert detect_language("x", hint="rust") == "rust"
    assert detect_language(SAMPLES["go"][0]) == "go"
    assert detect_language(SAMPLES["rust"][0]) == "rust"
    assert detect_language("<?php\nfunction a($b) { echo $b; }\n") == "php"
    with pytest.raises(ValueError, match="Could not tell"):
        detect_language("This is only some English text without any programming in it.")


def test_input_errors():
    with pytest.raises(ValueError, match="No code"):
        summarize_code("  \n ")
    with pytest.raises(ValueError, match="handles up to"):
        summarize_code("a" * (MAX_CODE_CHARS + 1), "python")


def test_code_without_definitions():
    r = summarize_code("x = 1\nprint(x)\n", "python")
    assert r["num_functions"] == 0 and r["ranking"] == [] and "script" in r["summary"][-1]


def test_summarizes_its_own_project():
    for name in ("app.py", "paper_summarizer/heap.py", "paper_summarizer/graph.py", "public/app.js"):
        r = summarize_code((ROOT / name).read_text(encoding="utf-8"), filename=name)
        assert r["num_functions"] > 0 and r["summary"] and r["keywords"]
    heap = summarize_code((ROOT / "paper_summarizer/heap.py").read_text(encoding="utf-8"), filename="heap.py")
    assert names(heap, "classes") == {"MinHeap"} and "top_k" in names(heap, "functions")


# ----------------------------------------------------------------------- API
@pytest.fixture()
def client():
    return web.app.test_client()


def post(client, **body):
    return client.post("/api/summarize-code", json=body)


def test_api_summarize_code(client):
    r = post(client, code=PY, filename="cart.py")
    d = r.get_json()
    assert r.status_code == 200 and d["source"] == "cart.py" and d["language"] == "Python"
    assert d["num_functions"] == 5 and d["summary"] and d["keywords"] and d["imports"] == ["math", "os"]
    assert post(client, code=PY).get_json()["source"] == "Pasted code"


def test_api_language_hint_and_keywords(client):
    d = post(client, code=SAMPLES["go"][0], language="go", keywords=3).get_json()
    assert d["language"] == "Go" and len(d["keywords"]) <= 3


def test_api_errors(client):
    assert "No code" in post(client).get_json()["error"]
    assert "No code" in post(client, code="   ").get_json()["error"]
    assert "No code" in post(client, code=5).get_json()["error"]
    r = post(client, code="just some words about graphs and sentences")
    assert r.status_code == 422 and "Could not tell" in r.get_json()["error"]
    r = post(client, code="a" * (MAX_CODE_CHARS + 1), language="python")
    assert r.status_code == 413 and "handles up to" in r.get_json()["error"]


def test_frontend_has_the_code_tab(client):
    html = client.get("/").data.decode()
    assert 'id="tab-code-btn"' in html and 'id="code-results"' in html
    assert "/api/summarize-code" in client.get("/app.js").data.decode()
