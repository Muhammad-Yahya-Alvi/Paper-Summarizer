(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const MAX_BYTES = 4 * 1024 * 1024;                       
  const EXTENSIONS = [".pdf", ".docx", ".txt", ".md"];
  const MAX_CODE_CHARS = 300000;                           // same limit as the server
  const CODE_EXTENSIONS = { py: "python", js: "javascript", jsx: "javascript", mjs: "javascript", ts: "typescript", tsx: "typescript",
    java: "java", cs: "csharp", c: "c", h: "c", cpp: "cpp", cc: "cpp", hpp: "cpp", go: "go", rs: "rust", php: "php", rb: "ruby" };
  const state = { tab: "upload", file: null, result: null, busy: false, codeResult: null, codeName: "", codeLoaded: "" };

  function el(tag, props = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) k === "text" ? (node.textContent = v) : node.setAttribute(k, v);
    node.append(...[].concat(children));
    return node;
  }

  function notice(message) {
    $("notice").textContent = message;
    $("notice").hidden = !message;
  }

  const fmt = (n) => Number(n).toLocaleString("en-US");

  // -------------------------------------------------------------------- input
  function setTab(name) {
    state.tab = name;
    $("tab-upload-btn").setAttribute("aria-selected", String(name === "upload"));
    $("tab-paste-btn").setAttribute("aria-selected", String(name === "paste"));
    $("tab-code-btn").setAttribute("aria-selected", String(name === "code"));
    $("panel-upload").hidden = name !== "upload";
    $("panel-paste").hidden = name !== "paste";
    $("panel-code").hidden = name !== "code";
    $("sliders").hidden = name === "code";               // the sliders only apply to papers
    notice("");
    refreshView();
  }

  // shows the results (or the empty message) that belong to the selected tab
  function refreshView() {
    const code = state.tab === "code";
    const shown = code ? state.codeResult : state.result;
    $("results").hidden = code || !state.result;
    $("code-results").hidden = !code || !state.codeResult;
    $("empty").hidden = !!shown;
    $("empty-title").textContent = code ? "Paste some code to get started" : "Upload a paper to get started";
    $("empty-body").textContent = code ? "Its summary, functions and key terms will appear here." : "Your summary and keywords will appear here.";
  }

  function setFile(file) {
    if (file) {
      if (!EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext))) return notice("Unsupported file type. Please use PDF, DOCX, TXT or MD.");
      if (file.size > MAX_BYTES) return notice("This file is larger than 4 MB, the limit of the online version. Paste the text instead, use a smaller file, or run the app locally.");
      notice("");
    } else {
      $("file").value = "";
    }
    state.file = file;
    $("file-name").textContent = file ? file.name : "";
    $("file-chip").hidden = !file;
    $("drop-main").hidden = $("drop-hint").hidden = !!file;
  }

  // ---------------------------------------------------------------- summarize
  async function summarize() {
    if (state.busy) return;
    if (state.tab === "code") return summarizeCode();
    const text = $("text").value.trim();
    const file = state.tab === "upload" ? state.file : null;
    if (!file && !text) return notice("No input yet. Upload a file or paste some text, then press Summarize.");

    const form = new FormData();
    form.append("sentences", $("sentences").value);
    form.append("keywords", $("keywords").value);
    file ? form.append("file", file) : form.append("text", text);

    state.busy = true;
    $("go").disabled = true;
    $("go").textContent = "Summarizing…";
    notice("");
    try {
      const res = await fetch("/api/summarize", { method: "POST", body: form });
      let data = null;
      try { data = await res.json(); } catch (_) { /* not JSON */ }
      if (!res.ok) throw new Error((data && data.error) || "The server returned an error (" + res.status + "). Please try again.");
      state.result = data;
      draw(data);
    } catch (e) {
      notice(e instanceof TypeError ? "Could not reach the server. Check your connection and try again." : e.message);
    } finally {
      state.busy = false;
      $("go").disabled = false;
      $("go").textContent = "Summarize";
    }
  }

  // -------------------------------------------------------------- code summary
  function loadCodeFile(file) {
    if (!file) return;
    const ext = file.name.toLowerCase().split(".").pop();
    if (!CODE_EXTENSIONS[ext]) return notice("Unsupported code file. Supported: Python, JavaScript, TypeScript, Java, C#, C, C++, Go, Rust, PHP and Ruby.");
    if (file.size > MAX_CODE_CHARS) return notice("This file is larger than the limit of the online version (about 300 KB). Open a smaller file or paste a part of it.");
    const reader = new FileReader();
    reader.onload = () => {
      notice("");
      $("code").value = String(reader.result);
      $("language").value = CODE_EXTENSIONS[ext];
      state.codeName = file.name;
      state.codeLoaded = $("code").value;
      $("code-file-name").textContent = file.name;
      $("code-file-name").hidden = false;
    };
    reader.onerror = () => notice("This file could not be read.");
    reader.readAsText(file);
    $("code-file").value = "";
  }

  async function summarizeCode() {
    const code = $("code").value;
    if (!code.trim()) return notice("No code yet. Paste some code or open a code file, then press Summarize.");
    if (code.length > MAX_CODE_CHARS) return notice("This code is longer than 300,000 characters, the limit of the online version. Summarize one file or one part at a time.");
    const filename = code === state.codeLoaded ? state.codeName : "";

    state.busy = true;
    $("go").disabled = true;
    $("go").textContent = "Summarizing…";
    notice("");
    try {
      const res = await fetch("/api/summarize-code", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, language: $("language").value, filename, keywords: 10 }),
      });
      let data = null;
      try { data = await res.json(); } catch (_) { /* not JSON */ }
      if (!res.ok) throw new Error((data && data.error) || "The server returned an error (" + res.status + "). Please try again.");
      state.codeResult = data;
      drawCode(data);
    } catch (e) {
      notice(e instanceof TypeError ? "Could not reach the server. Check your connection and try again." : e.message);
    } finally {
      state.busy = false;
      $("go").disabled = false;
      $("go").textContent = "Summarize";
    }
  }

  function drawCode(r) {
    $("code-source").textContent = r.source + " · " + r.language;
    $("code-stat-lines").textContent = fmt(r.code_lines);
    $("code-stat-functions").textContent = fmt(r.num_functions);
    $("code-stat-edges").textContent = fmt(r.num_edges);

    $("code-summary-list").replaceChildren(...r.summary.map((s) => el("li", { text: s })));
    $("code-note").textContent = r.notes.join(" ");
    $("code-note").hidden = !r.notes.length;
    $("code-chips").replaceChildren(...r.keywords.map((k) => el("span", { class: "chip" }, [k.word, el("b", { text: String(k.count) })])));
    $("code-chips").parentElement.hidden = !r.keywords.length;

    $("code-imports").replaceChildren(...r.imports.map((name) => el("span", { class: "chip plain", text: name })));
    $("code-imports-card").hidden = !r.imports.length;

    const more = (shown, total) => total > shown ? [el("li", { text: "… and " + fmt(total - shown) + " more" })] : [];
    const signature = (f) => f.name + "(" + f.params.join(", ") + ")";
    const meta = (f) => ["Line " + f.line, f.lines + (f.lines === 1 ? " line" : " lines"), "complexity " + f.complexity]
      .concat(f.calls.length ? ["calls " + f.calls.join(", ")] : []).join(" · ");
    $("code-functions").replaceChildren(
      ...r.functions.map((f) => el("li", {}, [el("code", { text: signature(f) }), f.description, el("span", { class: "code-meta", text: meta(f) })])),
      ...more(r.functions.length, r.num_functions));
    if (!r.functions.length) $("code-functions").replaceChildren(el("li", { text: "No functions found." }));

    $("code-classes").replaceChildren(...r.classes.map((c) => el("li", {}, [
      el("code", { text: c.name }), c.description,
      el("span", { class: "code-meta", text: "Line " + c.line + " · " + c.kind + (c.bases ? " · extends " + c.bases : "") })])),
      ...more(r.classes.length, r.num_classes));
    $("code-classes-box").hidden = !r.classes.length;

    const byGraph = r.ranking_basis === "call graph";
    $("code-ranking-title").textContent = byGraph ? "Most central functions (TextRank on the call graph)" : "Longest functions (no calls between functions were found)";
    $("code-ranking").replaceChildren(...r.ranking.map((x) => el("li", {}, [el("code", { text: byGraph ? x.score.toFixed(4) : String(x.score) + " lines" }), x.name])));
    refreshView();
  }

  function downloadCode() {
    const r = state.codeResult;
    if (!r) return;
    const lines = ["CODE SUMMARY (" + r.source + ", " + r.language + ")", ...r.summary.map((s, i) => (i + 1) + ". " + s), "",
                   "KEY TERMS", r.keywords.map((k) => k.word).join(", "), "",
                   "IMPORTS", r.imports.join(", ") || "none", "",
                   "FUNCTIONS", ...r.functions.map((f) => f.name + "(" + f.params.join(", ") + ")  line " + f.line + "  - " + f.description), "",
                   "CLASSES", ...(r.classes.length ? r.classes.map((c) => c.name + "  line " + c.line + "  - " + c.description) : ["none"]), ""];
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" }));
    const a = el("a", { href: url, download: "code-summary.txt" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // ------------------------------------------------------------------- output
  function draw(r) {
    $("empty").hidden = true;
    $("results").hidden = false;
    $("source").textContent = r.source;
    $("stat-words").textContent = fmt(r.words);
    $("stat-sentences").textContent = fmt(r.num_sentences);
    $("stat-edges").textContent = fmt(r.num_edges);

    $("summary-list").replaceChildren(...r.summary.map((s) => el("li", { text: s })));
    $("chips").replaceChildren(...r.keywords.map((k) => el("span", { class: "chip" }, [k.word, el("b", { text: String(k.count) })])));

    const max = Math.max(...r.keywords.map((k) => k.count), 1);
    $("bars").replaceChildren(...r.keywords.map((k) => {
      const fill = el("div", { class: "fill" });
      fill.style.width = (k.count / max * 100) + "%";
      return el("div", { class: "bar" }, [el("span", { text: k.word }), el("div", { class: "track" }, [fill]), el("span", { class: "n", text: String(k.count) })]);
    }));
    $("ranking").replaceChildren(...r.ranking.map((x) => el("li", {}, [el("code", { text: x.score.toFixed(4) }), x.sentence])));
  }

  function download() {
    const r = state.result;
    if (!r) return;
    const lines = ["SUMMARY (" + r.source + ")", ...r.summary.map((s, i) => (i + 1) + ". " + s), "",
                   "KEYWORDS", r.keywords.map((k) => k.word).join(", "), "",
                   "SENTENCE RANKING", ...r.ranking.map((x) => x.score.toFixed(4) + "  " + x.sentence), ""];
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" }));
    const a = el("a", { href: url, download: "summary.txt" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // --------------------------------------------------------------------- init
  document.addEventListener("DOMContentLoaded", () => {
    $("tab-upload-btn").addEventListener("click", () => setTab("upload"));
    $("tab-paste-btn").addEventListener("click", () => setTab("paste"));
    $("tab-code-btn").addEventListener("click", () => setTab("code"));
    $("code-file-btn").addEventListener("click", () => $("code-file").click());
    $("code-file").addEventListener("change", (e) => loadCodeFile(e.target.files[0] || null));
    $("code-download").addEventListener("click", downloadCode);
    $("file").addEventListener("change", (e) => setFile(e.target.files[0] || null));
    $("file-remove").addEventListener("click", (e) => { e.preventDefault(); setFile(null); });
    const zone = $("dropzone");
    ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add("over"); }));
    ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.remove("over"); }));
    zone.addEventListener("drop", (e) => e.dataTransfer.files.length && setFile(e.dataTransfer.files[0]));
    for (const id of ["sentences", "keywords"]) $(id).addEventListener("input", () => ($(id + "-out").textContent = $(id).value));
    $("go").addEventListener("click", summarize);
    $("download").addEventListener("click", download);
  });
})();
