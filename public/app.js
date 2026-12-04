(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const MAX_BYTES = 4 * 1024 * 1024;                       // the server limit is about 4.4 MB
  const EXTENSIONS = [".pdf", ".docx", ".txt", ".md"];
  const state = { tab: "upload", file: null, result: null, busy: false };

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
    $("panel-upload").hidden = name !== "upload";
    $("panel-paste").hidden = name !== "paste";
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
