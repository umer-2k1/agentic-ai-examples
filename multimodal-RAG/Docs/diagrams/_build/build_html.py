#!/usr/bin/env python3
"""Build the interactive HTML page (inline SVG + dock + JS) for the multimodal RAG architecture."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
SVG = (HERE / "architecture.svg").read_text()
APP_JS = (HERE / "app.js").read_text()
FONT = (HERE / "virgil.dataurl").read_text().strip()

INFO = {
    "promise": "<strong>One line to remember.</strong> A PDF goes in once. Every chunk — page text, table markdown, or a VLM caption — lands in one collection. Each question becomes one vector. Every answer cites the page it came from.",
    "upload": "<strong>Upload.</strong> Drop a PDF in the UI or run the CLI. sha256 gives a document id; the manifest records status, pages and chunk counts in <code>data/manifests/</code>.",
    "extract": "<strong>Extract — PyMuPDF.</strong> Four readers per page: <code>get_text('blocks')</code> for prose, <code>find_tables()</code> for tables, <code>get_image_info()</code> for raster images, and <code>get_drawings()</code> for vector charts. A vector chart is hundreds of paths: cluster them, add its labels, then clip-render a PNG at 200 dpi.",
    "normalise": "<strong>Normalise.</strong> Page text becomes chunks (split at 1,500 characters). Each table becomes markdown with its header row. Each visual becomes a PNG under <code>assets/{doc_id}/</code>. Text inside tables and figures is removed from the text chunk, so nothing is indexed twice.",
    "caption": "<strong>Caption.</strong> Each visual goes to a vision model — OpenRouter free chain, 4 calls in parallel. The prompt asks for 60–120 factual words: numbers, axis labels, units, trend. Text labels inside the crop are appended. Results are cached by image hash.",
    "embed": "<strong>Embed.</strong> Text, table markdown and captions all use one model: Qdrant Cloud Inference with <code>all-MiniLM-L6-v2</code> → 384 floats. One vector space means one query can rank text, tables and charts together.",
    "upsert": "<strong>Upsert.</strong> One point per chunk: the vector plus a payload — <code>modality</code> (text | table | visual), <code>page</code>, <code>content</code>, <code>document_id</code>, and for visuals <code>asset_path</code> and <code>bbox</code>. Point ids are deterministic, so a re-ingest overwrites instead of duplicating.",
    "idx-vector": "<strong>Vector · 384 floats.</strong> Cosine similarity compares meaning. The same model must embed documents and questions — otherwise the ranking becomes random.",
    "idx-payload": "<strong>Payload · what makes one record.</strong> Every record says what it is and where it came from: modality, page, content, document_id. That drives the route (visual hit → attach the PNG) and the citation ([p3]).",
    "idx-assets": "<strong>Where the originals live.</strong> The PNGs live on disk, not inside Qdrant. Search uses the caption; answering uses the pixels. Manifests track ingestion status; <code>captions/</code> is a hash cache.",
    "question": "<strong>Question.</strong> You type in the UI or POST <code>/api/query</code>. The response is a server-sent event stream: meta (sources) first, then tokens, then done. k defaults to 6; a modality filter can narrow the search to text, table or visual.",
    "embedq": "<strong>Embed query.</strong> The question goes through the same 384-d model as the documents. This is what makes cross-modal search work: a sentence about solar power lands next to the pie-chart caption.",
    "search": "<strong>Top-k search.</strong> Qdrant compares the question vector to every point in <code>multimodal_rag</code> by cosine similarity. It fetches 15+ candidates and keeps the best k. Optional filter: only text, only tables or only visuals.",
    "select": "<strong>Select evidence.</strong> Two rules: (1) if the top chunk's page has a figure, that figure joins the hits; (2) if no visual is in the top k, keep the best visual only if its score ≥ 0.9 × the top score. The k chunks become labelled context blocks: <code>[p3 · table]</code>.",
    "route": "<strong>Route.</strong> Any visual hit? Send the context plus up to 2 original PNGs to a vision model. Otherwise send text and markdown tables to a text model. If every model fails or is rate-limited, the answer falls back to caption text — OpenRouter text rate limits fall back to Groq.",
    "answer": "<strong>Answer.</strong> Tokens stream to the UI as they arrive. The prompt forces citations like [p3] and says “not in the document” when evidence is missing. Evidence cards show each chunk with modality, page and score; click a thumbnail to open the original chart.",
    "observe": "<strong>Traced.</strong> Every stage is an OpenTelemetry span: <code>retrieval.search</code>, <code>llm.stream</code>, <code>ingest.caption</code> and more. With <code>LANGSMITH_API_KEY</code> set the spans go to LangSmith over OTLP; otherwise to <code>data/traces.jsonl</code>.",
    "evaluate": "<strong>Checked.</strong> <code>eval/questions.json</code> holds 73 questions: 22 simple, 22 visual, 12 relationship, 13 missing (negative) and 4 cross-document. It tests correct answers and honest “not in the document” replies.",
    "ex-chart": "<strong>Ask a chart.</strong> The query matches the pie-chart caption on p8. A visual hit → the vision model reads the chart image and answers 34% [p8].",
    "ex-number": "<strong>Ask a number.</strong> No visual lands in the top 6, so the route is text. The model reads prose and tables and answers 1,480 [p2].",
    "ex-rel": "<strong>Ask a relationship.</strong> The answer is in the relationship map — a vector diagram found with <code>get_drawings()</code>, rendered to PNG and captioned → vision route → Dr Hina Qureshi [p8].",
    "ex-missing": "<strong>Ask something missing.</strong> The top hits are the growth page, but no chunk holds BMI at age 2. The model must say “not in the document” — no invented number.",
}

HITS = {
    "solar": [
        (8, "visual", 0.616, "Pie chart: grid 51%, solar 34%, purchased renewables 15%"),
        (1, "visual", 0.545, "Facility illustration: utilisation 82%, solar 34%"),
        (6, "visual", 0.522, "Supply-chain diagram + facility picture"),
        (8, "text", 0.509, "Sustainability & Facility Efficiency narrative"),
        (9, "text", 0.388, "Suggested multimodal RAG checks"),
        (2, "table", 0.339, "| Priority | 2026 target | Year-end status |"),
    ],
    "revenue": [
        (3, "table", 0.537, "| Metric | FY2025 | FY2026 | … Revenue | $132.0M |"),
        (3, "text", 0.446, "Financial Performance narrative"),
        (3, "visual", 0.420, "Quarterly Revenue Trend — line chart"),
        (2, "text", 0.420, "Executive Overview narrative"),
        (2, "table", 0.382, "| Priority | 2026 target | Year-end status |"),
        (9, "text", 0.381, "FY2027 outlook"),
    ],
    "qc": [
        (6, "text", 0.425, "Supply-chain paragraph → Quality Lab"),
        (9, "table", 0.305, "Risk register"),
        (7, "table", 0.288, "SLA table"),
        (9, "text", 0.261, "Suggested RAG checks"),
        (5, "text", 0.238, "Product portfolio"),
        (6, "visual", 0.220, "Supply-chain diagram → Quality Lab, Singapore"),
    ],
    "clinician": [
        (9, "text", 0.505, "Care transition note"),
        (8, "text", 0.470, "Family, Care Team & Record Relationships"),
        (8, "visual", 0.469, "Relationship map — Dr Hina Qureshi · Both"),
        (6, "text", 0.450, "Medications & Treatment"),
        (5, "text", 0.392, "Diagnoses & Conditions"),
        (2, "table", 0.371, "Family history table"),
    ],
    "employees": [
        (3, "text", 0.562, "Financial performance narrative"),
        (8, "text", 0.540, "Sustainability & facility efficiency"),
        (7, "text", 0.512, "Customer support & service quality"),
        (9, "text", 0.489, "Risk register & 2027 outlook"),
        (4, "text", 0.485, "Regional operations"),
        (2, "text", 0.470, "Executive overview → 1,480 employees"),
    ],
    "bmi2": [
        (3, "text", 0.666, "Growth & Anthropometrics section"),
        (3, "table", 0.467, "Growth table — no Ayaan row at age 2"),
        (1, "visual", 0.453, "Cover illustration"),
        (4, "text", 0.362, "Developmental milestones"),
        (2, "table", 0.359, "Family history table"),
        (3, "visual", 0.251, "Ayaan height-for-age chart"),
    ],
}


def hits(key):
    return [dict(p=p, m=m, s=s, t=t) for p, m, s, t in HITS[key]]


def ask(key, label, question, route, example, notes):
    return dict(kind="ask", label=label, q=question, route=route, example=example,
                hits=hits(key), notes=notes)


RUNS = {
    "ingest_nova": {
        "kind": "ingest", "label": "NovaCore report",
        "notes": {
            "upload": "<strong>Upload — NovaCore report.</strong> Drop the PDF. sha256 → <code>doc_3fec5ddc9a4e</code>; the manifest gets 9 pages.",
            "extract": "<strong>Extract — PyMuPDF.</strong> 54 text blocks · 8 tables · 8 embedded images · 0 vector clusters. Every chart in this PDF is a raster image.",
            "normalise": "<strong>Normalise.</strong> 9 page-text chunks · 8 markdown tables · 8 PNG crops in <code>assets/doc_3fec…/</code>.",
            "caption": "<strong>Caption.</strong> 8 figures go to the free vision chain (4 workers). The first run is slow; results are cached by image hash.",
            "embed": "<strong>Embed.</strong> 25 chunks → 25 × 384-d vectors with Qdrant Cloud Inference.",
            "upsert": "<strong>Upsert.</strong> 25 points written: 9 text · 8 tables · 8 visuals.",
        },
        "endNote": "<strong>Indexed.</strong> 25 points sit in <code>multimodal_rag</code>. With both PDFs the collection holds 55 points.",
        "summary": ["25 points", "9 text", "8 tables", "8 visuals", "8 raster", "0 vector"],
    },
    "ingest_sid": {
        "kind": "ingest", "label": "Siddiqui children",
        "notes": {
            "upload": "<strong>Upload — Siddiqui children's record.</strong> sha256 → <code>doc_4c41f24b377f</code>; the manifest gets 9 pages.",
            "extract": "<strong>Extract — PyMuPDF.</strong> 130 text blocks · 10 tables · 8 raster images · 2 vector clusters (p3 growth chart, p8 relationship map).",
            "normalise": "<strong>Normalise.</strong> 10 page-text chunks · 10 markdown tables · 10 PNGs. The two vector charts are now ordinary images.",
            "caption": "<strong>Caption.</strong> 10 figures → vision model (4 workers). Text labels found inside the crops are appended to each caption.",
            "embed": "<strong>Embed.</strong> 30 chunks → 30 × 384-d vectors.",
            "upsert": "<strong>Upsert.</strong> 30 points written: 10 text · 10 tables · 10 visuals.",
        },
        "endNote": "<strong>Indexed.</strong> 30 points sit in <code>multimodal_rag</code>. With both PDFs the collection holds 55 points.",
        "summary": ["30 points", "10 text", "10 tables", "10 visuals", "8 raster", "2 vector"],
    },
    "ask_solar": ask(
        "solar", "Solar share", "What share of Penang electricity came from solar?", "vision", "ex-chart",
        {
            "question": INFO["question"] + " You ask: “What share of Penang electricity came from solar?”",
            "embedq": INFO["embedq"] + " One vector for “solar power share in Penang”.",
            "search": "<strong>Top-k search.</strong> The question vector is compared with all 55 points in <code>multimodal_rag</code> (cosine, k = 6). Best hit: the pie-chart caption on p8 — 0.616.",
            "select": INFO["select"] + " The three visual hits (p8, p1, p6) stay in the context.",
            "route": "<strong>Route → vision LLM.</strong> Three of the six hits are visual. The original pie-chart PNG (p8) is attached — up to 2 images per call.",
            "answer": "<strong>Answer → 34% [p8].</strong> The vision model reads the Solar slice directly from the chart. Six evidence cards sit under the answer.",
        },
    ),
    "ask_revenue": ask(
        "revenue", "FY2026 revenue", "What was FY2026 revenue?", "vision", None,
        {
            "question": INFO["question"] + " You ask: “What was FY2026 revenue?”",
            "search": "<strong>Top-k search.</strong> Best hit: the p3 markdown table (0.537). The p3 quarterly chart also lands in the top 6 (0.420) — same page rule.",
            "select": INFO["select"] + " Because the top chunk is on p3, the p3 chart joins the hits.",
            "route": "<strong>Route → vision LLM.</strong> A visual hit is present (chart p3, 0.420), so the chart PNG is attached with the table.",
            "answer": "<strong>Answer → USD 132.0M [p3].</strong> The table row and the chart agree. The table is the primary source.",
        },
    ),
    "ask_qc": ask(
        "qc", "Quality Lab", "Where is the critical quality-control point?", "vision", None,
        {
            "question": INFO["question"] + " You ask: “Where is the critical quality-control point?”",
            "search": "<strong>Top-k search.</strong> Best hit: the supply-chain text on p6 (0.425). The p6 supply-chain diagram is also retrieved (0.220).",
            "select": INFO["select"] + " The p6 diagram is the visual evidence.",
            "route": "<strong>Route → vision LLM.</strong> The p6 diagram is a visual hit — its PNG is attached to the prompt.",
            "answer": "<strong>Answer → Quality Lab, Singapore [p6].</strong> Read from the diagram: the critical control point before the regional hubs.",
        },
    ),
    "ask_clinician": ask(
        "clinician", "Clinician for both", "Which clinician treats both children?", "vision", "ex-rel",
        {
            "question": INFO["question"] + " You ask: “Which clinician treats both children?”",
            "search": "<strong>Top-k search.</strong> Best hits: the p8 text (0.470) and the p8 relationship map (0.469) — a vector diagram turned into a PNG.",
            "select": INFO["select"] + " The relationship map (p8 visual) is kept in the context.",
            "route": "<strong>Route → vision LLM.</strong> The relationship map is a visual hit; its PNG is attached.",
            "answer": "<strong>Answer → Dr Hina Qureshi [p8].</strong> The vision model reads the map: “Paediatrician · Both · 19 visits”.",
        },
    ),
    "ask_employees": ask(
        "employees", "Employees?", "How many employees did NovaCore have at year end?", "text", "ex-number",
        {
            "question": INFO["question"] + " You ask: “How many employees did NovaCore have at year end?”",
            "search": "<strong>Top-k search.</strong> All six hits are text (top 0.562). No visual is anywhere near the top score.",
            "select": INFO["select"] + " No visual hit — only text blocks become context.",
            "route": "<strong>Route → text LLM.</strong> No visual hit, so text and markdown tables only. Cheaper call, same accuracy.",
            "answer": "<strong>Answer → 1,480 [p2].</strong> The text model reads the executive overview. Every number cites its page.",
        },
    ),
    "ask_bmi2": ask(
        "bmi2", "BMI at age 2?", "What was Ayaan's BMI at age 2?", "vision", "ex-missing",
        {
            "question": INFO["question"] + " You ask: “What was Ayaan's BMI at age 2?” — a question the document cannot answer.",
            "search": "<strong>Top-k search.</strong> The growth page comes back, but no chunk holds BMI at age 2. The table starts at age 4 for Ayaan.",
            "select": INFO["select"] + " The hits include visual chunks (cover p1, height chart p3), so they are kept.",
            "route": "<strong>Route → vision LLM.</strong> Visual hits exist — images are attached. The model still has no value for age 2.",
            "answer": "<strong>Answer → “not in the document”.</strong> The model refuses instead of inventing a number. That is a pass in the negative test set.",
        },
    ),
}

CSS = """
@font-face{font-family:"Virgil";src:url(__FONT__) format("woff2");}
*{box-sizing:border-box}
[hidden]{display:none!important}
html,body{margin:0;background:#fff;color:#111}
body{font-family:"Virgil","Excalifont","Comic Sans MS",cursive;padding:10px clamp(10px,2vw,24px) 36px;background:#fff}
.page{max-width:2000px;margin:0 auto}
.diagram-wrap{background:#fff;border-radius:10px;overflow:hidden}
.diagram-wrap svg{display:block;width:100%;height:auto}
.tile,.card,.example,.promise{cursor:pointer;transition:filter .2s ease}
.tile:hover,.tile:focus-visible{filter:drop-shadow(0 5px 6px rgba(37,99,235,.22));outline:none}
.tile:hover .tile-outline,.tile:focus-visible .tile-outline,.tile.lit .tile-outline{stroke:#2563eb;stroke-width:3.3}
.tile.lit .tile-bg{fill:#f1f7ff}
.tile.lit{filter:drop-shadow(0 5px 6px rgba(37,99,235,.22))}
.card:hover .card-outline,.card:focus-visible .card-outline,.card.lit .card-outline{stroke:#2563eb;stroke-width:3}
.card:hover,.card:focus-visible{filter:drop-shadow(0 4px 5px rgba(37,99,235,.18));outline:none}
.card.lit{filter:drop-shadow(0 4px 5px rgba(37,99,235,.18))}
.card.lit .card-bg{fill:#f1f7ff}
.example:hover .ex-outline,.example:focus-visible .ex-outline,.example.lit .ex-outline{stroke:#2563eb;stroke-width:3.4}
.example:hover,.example:focus-visible{filter:drop-shadow(0 6px 7px rgba(37,99,235,.22));outline:none}
.example.lit{filter:drop-shadow(0 6px 7px rgba(37,99,235,.24))}
.promise:hover .promise-outline,.promise:focus-visible .promise-outline,.promise.lit .promise-outline{stroke:#2563eb;stroke-width:3.4}
.promise:hover,.promise:focus-visible{filter:drop-shadow(0 5px 6px rgba(37,99,235,.2));outline:none}
.zone{transition:filter .25s ease}
.zone.lit{filter:drop-shadow(0 0 16px rgba(37,99,235,.35))}
.zone.lit .zone-outline{stroke:#2563eb;stroke-width:3.2}
a text{transition:fill .2s,opacity .2s}
a:hover text{fill:#2563eb;opacity:.9}
#fx *{pointer-events:none}
.dock{margin:14px auto 0;max-width:2000px;border:2.5px solid #151515;border-radius:18px 20px 17px 22px;background:#fff;padding:14px 18px 13px;display:flex;flex-direction:column;gap:10px;box-shadow:5px 7px 0 rgba(21,21,21,.08)}
.dock-row{display:flex;align-items:center;flex-wrap:wrap;gap:8px 10px}
.dock-badge{display:inline-block;background:#4dabf7;color:#06131c;border:2px solid #151515;border-radius:9px;padding:3px 10px;font-size:16px;line-height:1.15;transform:rotate(-1.4deg)}
.dock-title{font-size:20px;margin-right:2px}
.dock-label{font-size:15px;color:#495057;border:1.5px solid #ced4da;border-radius:8px;padding:2px 9px;background:#f8f9fa}
.dock-sep{width:1px;height:24px;background:rgba(21,21,21,.2);margin:0 4px}
.chip{font-family:inherit;font-size:16px;line-height:1.1;color:#111;background:#fff;border:2px solid #151515;border-radius:11px 14px 12px 15px;padding:7px 12px 6px;cursor:pointer;transition:transform .15s,background .2s,box-shadow .2s;white-space:nowrap}
.chip:hover{background:#e7f5ff;transform:translateY(-1px) rotate(-.5deg);box-shadow:2px 3px 0 rgba(37,99,235,.15)}
.chip:active{transform:translateY(1px) rotate(0)}
.chip.active{background:#d0ebff;border-color:#1c7ed6;color:#0b3d6e;box-shadow:2px 3px 0 rgba(37,99,235,.18)}
.chip:focus-visible,.auto-btn:focus-visible{outline:3px solid #4dabf7;outline-offset:2px}
.auto-btn{margin-left:auto;font-family:inherit;font-size:17px;line-height:1.1;color:#111;cursor:pointer;border:2px solid #151515;border-radius:13px 15px 12px 16px;padding:7px 15px 6px;background:repeating-linear-gradient(-45deg,#fff3bf 0 7px,#fffdf2 7px 14px);transition:transform .15s,filter .2s;white-space:nowrap}
.auto-btn:hover{transform:translateY(-1px) rotate(.4deg);filter:brightness(1.03)}
.auto-btn:active{transform:translateY(1px)}
.auto-btn.running{background:repeating-linear-gradient(-45deg,#d0ebff 0 7px,#f4faff 7px 14px)}
.info-note{font-size:19px;line-height:1.45;color:#222;min-height:2.9em;border-top:1.6px dashed rgba(21,21,21,.25);padding-top:9px;transition:color .2s}
.info-note strong{color:#174ea6;font-weight:400}
.info-note code{font-family:inherit;background:#f1f3f5;border-radius:4px;padding:0 4px}
.info-note.pop{animation:notePop .25s ease}
@keyframes notePop{0%{transform:translateY(2px);opacity:.55}100%{transform:translateY(0);opacity:1}}
.hits{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;border-top:1px dashed rgba(21,21,21,.16);padding-top:8px;font-size:14px}
.hits-label{font-size:11px;letter-spacing:.09em;color:#6b7280;margin-right:2px}
.hit{display:inline-flex;align-items:center;gap:6px;border:1.5px solid #cbd5e1;border-radius:9px;padding:3px 8px;background:#fff;white-space:nowrap}
.hit b{font-weight:400;color:#495057}
.mod{font-size:10px;letter-spacing:.05em;text-transform:uppercase;border-radius:4px;padding:1px 5px}
.mod.text{background:#a5d8ff;color:#0b3d6e}
.mod.table{background:#b2f2bb;color:#1b5e20}
.mod.visual{background:#ffd8a8;color:#7a3e00}
.route-pill{margin-left:auto;font-size:12px;letter-spacing:.06em;text-transform:uppercase;border:1.5px solid #151515;border-radius:8px;padding:2px 8px;background:#ffec99}
.route-pill.vision{background:#ffd8a8}
.route-pill.text{background:#a5d8ff}
@media (max-width:1200px){
  .diagram-wrap{overflow-x:auto}
  .diagram-wrap svg{min-width:1200px}
  .info-note{font-size:16px}.dock-title{font-size:18px}.chip,.auto-btn{font-size:14px;padding:6px 10px}
  .dock-label{font-size:13px}.auto-btn{margin-left:0}
}
@media (prefers-reduced-motion:reduce){
  .tile,.card,.example,.promise,.chip,.auto-btn,.info-note,.zone{transition:none!important;animation:none!important}
}
""".replace("__FONT__", FONT)


def build_html() -> str:
    info_js = json.dumps(INFO, ensure_ascii=False)
    runs_js = json.dumps(RUNS, ensure_ascii=False)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Two pipelines. One index. Every answer grounded. · Multimodal RAG</title>
<meta name="description" content="Interactive hand-drawn architecture of a multimodal RAG system: ingestion pipeline, shared Qdrant index and retrieval pipeline. Click tiles for explanations or run an ingest or a question." />
<style>
{CSS}
</style>
</head>
<body>
<div class="page">
  <div class="diagram-wrap">
{SVG}
  </div>

  <div class="dock" role="region" aria-label="Interactive diagram controls">
    <div class="dock-row">
      <span class="dock-badge">Interactive</span>
      <strong class="dock-title">Run a pipeline</strong>
      <span class="dock-hint" style="font-size:15px;color:#6b7280">or click any tile to read how it works</span>
      <button class="auto-btn" type="button" id="autoBtn">▶ Auto tour</button>
    </div>
    <div class="dock-row">
      <span class="dock-label">1 · Ingest</span>
      <button class="chip" type="button" data-run="ingest_nova" aria-pressed="false">⬆ NovaCore PDF</button>
      <button class="chip" type="button" data-run="ingest_sid" aria-pressed="false">⬆ Siddiqui PDF</button>
      <span class="dock-sep" aria-hidden="true"></span>
      <span class="dock-label">2 · Ask</span>
      <button class="chip" type="button" data-run="ask_solar" aria-pressed="false">Solar share</button>
      <button class="chip" type="button" data-run="ask_revenue" aria-pressed="false">FY2026 revenue</button>
      <button class="chip" type="button" data-run="ask_qc" aria-pressed="false">Quality Lab</button>
      <button class="chip" type="button" data-run="ask_clinician" aria-pressed="false">Clinician for both</button>
      <button class="chip" type="button" data-run="ask_employees" aria-pressed="false">Employees?</button>
      <button class="chip" type="button" data-run="ask_bmi2" aria-pressed="false">BMI at age 2?</button>
    </div>
    <div class="info-note" id="infoNote" aria-live="polite"></div>
    <div class="hits" id="hitsPanel" hidden></div>
  </div>
</div>
<script>
window.__INFO__ = {info_js};
window.__RUNS__ = {runs_js};
</script>
<script>
{APP_JS}
</script>
</body>
</html>
"""


if __name__ == "__main__":
    html = build_html()
    (HERE / "architecture.html").write_text(html)
    print("html bytes:", len(html))
