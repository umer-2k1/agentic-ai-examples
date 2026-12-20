#!/usr/bin/env python3
"""Build the multimodal RAG architecture diagram as SVG (hand-drawn whiteboard style)."""

from __future__ import annotations

import json
import math
import zlib
from pathlib import Path

from rough import (INK, INK2, MUTED, SOFT, GREEN_D, CYAN_D, VIOLET_D, BLUE_D,
                   PASTEL, arrow, ell_path, esc, rich_text, rr_path, sparkle, text, underline)

HERE = Path(__file__).parent
FONT = (HERE / "virgil.dataurl").read_text().strip()

W, H = 2000, 1544
ZONE_X, ZONE_W = 60, 1880
Z1_Y, Z1_H = 272, 292
Z2_Y, Z2_H = 600, 246
Z3_Y, Z3_H = 882, 292
TILE_W, TILE_H, TILE_GAP = 282, 162, 25
TILE_X = [92 + i * (TILE_W + TILE_GAP) for i in range(6)]   # 92, 399, 706, 1013, 1320, 1627
TILE_CX = [x + TILE_W / 2 for x in TILE_X]                   # 233, 540, 847, 1154, 1461, 1768
T1_Y, T3_Y = 350, 960
CY1, CY3 = T1_Y + TILE_H / 2, T3_Y + TILE_H / 2

# ------------------------------------------------------------------ content

TILES_ING = [
    dict(key="upload", num=1, title="Upload", pal="yellow", icon="upload",
         lines=["PDF → sha256 → doc_id", "manifest: status · pages · counts", "UI dropzone or CLI"]),
    dict(key="extract", num=2, title="Extract", pal="cyan", icon="extract",
         lines=["PyMuPDF, page by page:", "text blocks · find_tables()", "image bboxes · get_drawings()"]),
    dict(key="normalise", num=3, title="Normalise", pal="blue", icon="normalise",
         lines=["page text → chunks (≤ 1.5k chars)", "tables → markdown · visuals → PNG", "assets/{doc_id}/pNN_fN.png"]),
    dict(key="caption", num=4, title="Caption", pal="orange", icon="caption",
         lines=["OpenRouter free vision chain", "caption + labels · 4 workers", "cached by image sha256"]),
    dict(key="embed", num=5, title="Embed", pal="violet", icon="embed",
         lines=["Qdrant Cloud Inference", "all-MiniLM-L6-v2 · 384-d", "one vector per chunk"]),
    dict(key="upsert", num=6, title="Upsert", pal="green", icon="upsert",
         lines=["collection multimodal_rag", "vector + payload: modality,", "page, content, asset_path, bbox"]),
]

TILES_RET = [
    dict(key="question", num=7, title="Question", pal="yellow", icon="question",
         lines=["UI or CLI → POST /api/query", "SSE: meta → tokens → done", "k slider + modality chips"]),
    dict(key="embedq", num=8, title="Embed query", pal="violet", icon="embed",
         lines=["same 384-d model as ingestion", "Qdrant Cloud Inference", "question → one vector"]),
    dict(key="search", num=9, title="Top-k search", pal="cyan", icon="search",
         lines=["cosine similarity · k = 6", "fetch 15+ candidates, keep 6", "optional modality filter"]),
    dict(key="select", num=10, title="Select evidence", pal="blue", icon="select",
         lines=["top chunk's page brings its figure", "visual kept if ≥ 0.9 × top score", "k chunks → [p3 · table] blocks"]),
    dict(key="route", num=11, title="Route", pal="orange", icon="route",
         lines=["any visual hit? → Vision LLM", "attaches up to 2 original PNGs", "else → Text LLM + table markdown"]),
    dict(key="answer", num=12, title="Answer", pal="green", icon="answer",
         lines=["tokens stream to the UI", "[p3] citations + evidence cards", "rate limit → Groq text fallback"]),
]

PAYLOAD_ROWS = [
    ("blue", "TEXT", "p2 · FY2026 revenue reached USD 132.0M…"),
    ("green", "TABLE", "p3 · | Metric | FY2025 | FY2026 | …"),
    ("orange", "VISUAL", "p8 · caption + asset_path p08_f1.png"),
]

ASSET_LINES = [
    ("assets/", "PNG crops — the pixels the VLM reads"),
    ("manifests/", "status · pages · counts"),
    ("captions/", "cache keyed by image sha256"),
    ("route:", "modality = visual → attach the PNG"),
]

EXAMPLES = [
    dict(key="ex-chart", pal="violet", icon="pie", tag="ASK A CHART",
         q=["What share of Penang electricity", "came from solar?"],
         a="34%", cite="[p8]", note="vision route · reads the pie chart"),
    dict(key="ex-number", pal="orange", icon="table", tag="ASK A NUMBER",
         q=["How many employees did", "NovaCore have at year end?"],
         a="1,480", cite="[p2]", note="text route · no visual in top-k"),
    dict(key="ex-rel", pal="blue", icon="people", tag="ASK A RELATIONSHIP",
         q=["Which clinician treats", "both children?"],
         a="Dr Hina Qureshi", cite="[p8]", note="vision route · reads the family map"),
    dict(key="ex-missing", pal="cyan", icon="missing", tag="ASK SOMETHING MISSING",
         q=["What was Ayaan's BMI at age 2?"],
         a="not in the document", cite="", note="no invented number · refuses cleanly"),
]

INFO = {
    "promise": "One line to remember. A PDF goes in once. Every chunk (text, table, caption) lands in one collection. Each question becomes one vector, which finds evidence — and every answer cites the page it came from.",
    "upload": "Upload. You drop a PDF in the UI or run the CLI. The file is hashed (sha256) to get a document id, and a manifest records status, pages and chunk counts.",
    "extract": "Extract — PyMuPDF. Three readers per page: get_text('blocks') for prose, find_tables() for tables, get_image_info() for raster images, and get_drawings() for vector charts. A vector chart is hundreds of paths: cluster them, add the labels, then clip-render a PNG at 200 dpi.",
    "normalise": "Normalise. Page text becomes chunks (split at 1,500 characters). Each table becomes markdown with its header row. Each visual becomes a PNG under assets/{doc_id}/. Text inside tables and figures is removed from the text chunk so nothing is indexed twice.",
    "caption": "Caption. Each visual goes to a vision model (OpenRouter free chain, 4 parallel calls). The prompt asks for a factual 60–120 words: numbers, axis labels, units, trend. Labels found inside the crop are appended. Captions are cached by image hash.",
    "embed": "Embed. Text, table markdown and captions all use one model: Qdrant Cloud Inference with all-MiniLM-L6-v2 → 384 floats. One vector space means one query can rank text, tables and charts together.",
    "upsert": "Upsert. One point per chunk: the vector plus a payload — modality (text | table | visual), page, content, document_id, and for visuals asset_path and bbox. Point ids are deterministic, so a re-ingest overwrites instead of duplicating.",
    "idx-vector": "Vector. 384 floats per chunk. Cosine similarity compares meaning. The same model must embed documents and questions — otherwise the ranking is random.",
    "idx-payload": "Payload. Every record says what it is and where it came from: modality, page, content and document_id. That drives the route (visual hit → attach the PNG) and the citation ([p3]).",
    "idx-assets": "Originals and state. The PNGs live on disk, not inside Qdrant. Search uses the caption; answering uses the pixels. Manifests track ingestion status, and captions/ is a hash cache.",
    "question": "Question. You type in the UI or POST /api/query. The response is an event stream: meta (sources) first, then tokens, then done. k defaults to 6; a modality filter can narrow the search to text, table or visual.",
    "embedq": "Embed query. The question goes through the same 384-d model as the documents. This is what makes cross-modal search work: a sentence about solar power lands next to the pie-chart caption.",
    "search": "Top-k search. Qdrant compares the question vector to every point in multimodal_rag by cosine similarity. It fetches 15+ candidates and keeps the best k. Optional filter: only text, only tables or only visuals.",
    "select": "Select evidence. Two rules: (1) if the top chunk's page has a figure, that figure joins the hits; (2) if no visual is in the top k, keep the best visual only if its score ≥ 0.9 × the top score. The k chunks become labelled context blocks: [p3 · table] …",
    "route": "Route. Any visual hit? Send the context plus up to 2 original PNGs to a vision model. Otherwise send text and markdown tables to a text model. If every model fails or is rate-limited, the answer falls back to caption text — OpenRouter text rate limits fall back to Groq.",
    "answer": "Answer. Tokens stream to the UI as they arrive. The prompt forces citations like [p3] and says 'not in the document' when evidence is missing. Evidence cards show each retrieved chunk with modality, page and score; click a thumbnail to open the original chart.",
    "observe": "Traced. Every stage is an OpenTelemetry span: retrieval.search, llm.stream, ingest.caption and more. With LANGSMITH_API_KEY set the spans go to LangSmith over OTLP; otherwise to data/traces.jsonl.",
    "evaluate": "Checked. eval/questions.json has 73 questions: 22 simple, 22 visual, 12 relationship, 13 missing (negative) and 4 cross-document. It tests correct answers and honest 'not in the document' replies.",
    "ex-chart": "Ask a chart. The query matches the pie-chart caption on p8. A visual hit → the vision model reads the chart image and answers 34% [p8].",
    "ex-number": "Ask a number. No visual lands in the top 6, so the route is text. The model reads prose and tables and answers 1,480 [p2].",
    "ex-rel": "Ask a relationship. The answer is in the relationship map — a vector diagram found with get_drawings(), rendered to PNG, captioned → vision route → Dr Hina Qureshi [p8].",
    "ex-missing": "Ask something missing. The top hits are the growth page, but no chunk holds BMI at age 2. The model must say 'not in the document' — no invented number.",
}

# ------------------------------------------------------------------ svg parts

def hachure(zone: str) -> str:
    fill, line, _ = PASTEL[zone]
    return (f'<pattern id="hatch-{zone[0]}" width="10" height="10" patternUnits="userSpaceOnUse" '
            f'patternTransform="rotate(45)">'
            f'<rect width="10" height="10" fill="{fill}" fill-opacity="0.55"/>'
            f'<line x1="0" y1="0" x2="0" y2="10" stroke="{line}" stroke-width="3.4" stroke-opacity="0.85"/>'
            f'</pattern>')


def zone_fill(zone: str) -> str:
    return f"url(#hatch-{zone[0]})"


def tile(x, y, t: dict, cy: float) -> str:
    """One numbered step tile."""
    w, h = TILE_W, TILE_H
    st, _, _ = PASTEL[t["pal"]]
    key = t["key"]
    seed = zlib.crc32(key.encode()) % 9000 + 17
    out = [f'<g class="tile" id="tile-{key}" data-step="{key}" tabindex="0" role="button" aria-label="{t["num"]} · {esc(t["title"])}">']
    out.append(f'<path class="tile-bg" d="{rr_path(x, y, w, h, 16, 1.15, seed=seed)}" fill="#ffffff"/>')
    out.append(f'<path class="tile-outline" d="{rr_path(x, y, w, h, 16, 1.45, seed=seed + 3)}" fill="none" '
               f'stroke="{INK}" stroke-width="2.2" stroke-linejoin="round"/>')
    icx, icy = x + 42, y + 43
    out.append(f'<path d="{ell_path(icx, icy, 24, 24, 1.1, seed=seed + 5)}" fill="{st}" stroke="{INK}" stroke-width="1.8"/>')
    out.append(f'<g transform="translate({icx} {icy})" fill="none" stroke="{INK}" stroke-width="2.1" '
               f'stroke-linecap="round" stroke-linejoin="round">{ICON_PATHS[key]}</g>')
    out.append(text(x + 76, y + 51, t["title"], 20, INK2))
    nx, ny = x + w - 27, y + 27
    out.append(f'<path d="{ell_path(nx, ny, 12.5, 12.5, 0.5, 12, seed=seed + 8)}" fill="#ffffff" stroke="#9aa4b2" stroke-width="1.5"/>')
    out.append(text(nx, ny + 4.5, str(t["num"]), 13, "#5b6472", anchor="middle"))
    for i, line in enumerate(t["lines"]):
        out.append(text(x + 18, y + 93 + i * 19.5, line, 13.1, "#343a40"))
    out.append("</g>")
    return "\n".join(out)


# icons per step: reuse the sketch library
ICON_PATHS = {
    "upload": "", "extract": "", "normalise": "", "caption": "", "embed": "",
    "upsert": "", "question": "", "embedq": "", "search": "", "select": "",
    "route": "", "answer": "",
}


def load_icons():
    from rough import ICONS
    ICON_PATHS.update({
        "upload": ICONS["upload"], "extract": ICONS["extract"], "normalise": ICONS["normalise"],
        "caption": ICONS["caption"], "embed": ICONS["embed"], "upsert": ICONS["upsert"],
        "question": ICONS["question"], "embedq": ICONS["embed"], "search": ICONS["search"],
        "select": ICONS["select"], "route": ICONS["route"], "answer": ICONS["answer"],
    })


def zone_header(x, y, badge, title, subtitle, sub_fill, note, note_fill=MUTED, bw=None):
    if bw is None:
        bw = 54 if len(badge) <= 2 else 64
    parts = [
        f'<path d="{rr_path(x, y, bw, 52, 12, 0.9, seed=71)}" fill="#111111"/>',
        text(x + bw / 2, y + 35, badge, 22 if len(badge) <= 2 else 19, "#ffffff", anchor="middle"),
        rich_text(x + bw + 16, y + 36, [
            {"t": title, "size": 36, "fill": INK2},
            {"t": subtitle, "size": 20, "fill": sub_fill, "dx": 14},
        ]),
        text(x + ZONE_W - 36, y + 33, note, 14, note_fill, anchor="end"),
    ]
    return "\n".join(parts)


def index_card(x, y, w, h, key, title, body) -> str:
    seed = zlib.crc32(key.encode()) % 9000 + 5
    out = [f'<g class="card" id="{key}" data-step="{key}" tabindex="0" role="button" aria-label="{esc(title)}">']
    out.append(f'<path class="card-bg" d="{rr_path(x, y, w, h, 14, 1.1, seed=seed)}" fill="#ffffff"/>')
    out.append(f'<path class="card-outline" d="{rr_path(x, y, w, h, 14, 1.4, seed=seed + 4)}" fill="none" '
               f'stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>')
    out.append(text(x + 18, y + 29, title, 17, INK2))
    out.append(body)
    out.append("</g>")
    return "\n".join(out)


def build() -> str:
    load_icons()
    load_example_icons()
    o = []
    o.append(f'<svg xmlns="http://www.w3.org/2000/svg" id="diagram" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
             f'font-family="Virgil, Excalifont, cursive" role="img" '
             f'aria-label="Multimodal RAG architecture: an offline ingestion pipeline and an online retrieval pipeline share one Qdrant collection.">')
    o.append("<title>Multimodal RAG — two pipelines, one index</title>")
    o.append("<defs>")
    o.append(f'<style>@font-face{{font-family:"Virgil";src:url({FONT}) format("woff2");}}</style>')
    o.append('<pattern id="dots" width="30" height="30" patternUnits="userSpaceOnUse">'
             '<circle cx="15" cy="15" r="1.15" fill="#d7dce2" opacity="0.75"/></pattern>')
    for p in ("yellow", "green", "violet", "orange", "blue", "cyan"):
        o.append(hachure(p))
    o.append("</defs>")
    # paper
    o.append(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')
    o.append(f'<rect width="{W}" height="{H}" fill="url(#dots)"/>')

    # ---------------- header ----------------
    o.append('<g id="header">')
    o.append(text(80, 78, "Two pipelines. One index. Every answer grounded.", 50, "#111111"))
    o.append(underline(86, 98, 1272, 99, "#4dabf7", 8))
    o.append(text(80, 146, "Multimodal RAG — PDF text, tables and charts become one searchable Qdrant collection", 25, GREEN_D))
    o.append(sparkle(1372, 44, 10, "#ffd43b"))
    o.append(sparkle(1416, 66, 8, "#4dabf7"))
    o.append(sparkle(1450, 40, 7, "#9775fa"))
    o.append(sparkle(1424, 98, 5, "#4dabf7"))
    o.append('<a href="https://buildarc.ai" target="_blank" rel="noopener">'
             + text(1920, 62, "buildarc.ai", 22, "#111111", anchor="end", extra='opacity="0.52"') + "</a>")
    o.append("</g>")

    # ---------------- promise box ----------------
    o.append(f'<g class="promise" id="promiseBox" data-step="promise" tabindex="0" role="button" aria-label="one-line summary">')
    px, py, pw, ph = 690, 174, 620, 64
    o.append(f'<path class="promise-bg" d="{rr_path(px, py, pw, ph, 20, 1.2, seed=11)}" fill="#ffffff"/>')
    o.append(f'<path d="{rr_path(px, py, pw, ph, 20, 1.2, seed=11)}" fill="{zone_fill("yellow")}"/>')
    o.append(f'<path class="promise-outline" d="{rr_path(px, py, pw, ph, 20, 1.5, seed=14)}" fill="none" '
             f'stroke="{INK}" stroke-width="2.5" stroke-linejoin="round"/>')
    o.append(text(1000, py + 42, "PDF in → 1 index · 1 query · cited answers", 25, INK2, anchor="middle"))
    o.append("</g>")

    # ---------------- zone 1 · ingestion ----------------
    o.append('<g class="zone" id="zone-ingest">')
    o.append(f'<path class="zone-bg" d="{rr_path(ZONE_X, Z1_Y, ZONE_W, Z1_H, 22, 1.6, seed=21)}" fill="{zone_fill("green")}"/>')
    o.append(f'<path class="zone-outline" d="{rr_path(ZONE_X, Z1_Y, ZONE_W, Z1_H, 22, 2.0, seed=24)}" fill="none" '
             f'stroke="{INK}" stroke-width="2.7" stroke-linejoin="round"/>')
    o.append(zone_header(92, 288, "01", "Ingestion", "· offline · once per PDF · the slow, expensive half",
                         GREEN_D, "starts on upload or CLI"))
    for i, t in enumerate(TILES_ING):
        o.append(tile(TILE_X[i], T1_Y, t, CY1))
    for i in range(5):
        o.append(arrow(TILE_X[i] + 285, CY1, TILE_X[i] + 304, CY1, sw=2.1, seed=40 + i, head_len=7, curve=0.5, head_ang=28))
    o.append(sparkle(100, 542, 8, "#ffd43b", sw=1.2))
    o.append(text(116, 547, "Vector charts are not images to PyMuPDF: get_drawings() clusters + labels → clip render at 200 dpi → a PNG the VLM can read.", 14.5, GREEN_D))
    o.append("</g>")

    # connector 1 → 2
    o.append(arrow(1000, 566, 1000, 598, sw=2.8, seed=61, head_len=12))
    o.append(text(1014, 589, "writes 1 point per chunk", 13.5, MUTED))

    # ---------------- zone 2 · shared index ----------------
    o.append('<g class="zone" id="zone-index">')
    o.append(f'<path class="zone-bg" d="{rr_path(ZONE_X, Z2_Y, ZONE_W, Z2_H, 22, 1.6, seed=31)}" fill="{zone_fill("cyan")}"/>')
    o.append(f'<path class="zone-outline" d="{rr_path(ZONE_X, Z2_Y, ZONE_W, Z2_H, 22, 2.0, seed=34)}" fill="none" '
             f'stroke="{INK}" stroke-width="2.7" stroke-linejoin="round"/>')
    o.append(zone_header(92, 616, "IDX", "Shared index", "· Qdrant Cloud · collection multimodal_rag · 384-d · cosine",
                         CYAN_D, "the only state both pipelines share", bw=64))
    cy0 = 682
    ch = 146
    # vector card
    body_a = (text(110, cy0 + 62, "[ 0.021, −0.118, … , 0.044 ]", 14.5, "#343a40")
              + text(110, cy0 + 90, "cosine similarity", 13.2, "#343a40")
              + text(110, cy0 + 114, "one model for documents + questions", 13.2, "#343a40"))
    o.append(index_card(92, cy0, 330, ch, "idx-vector", "Vector · 384 floats", body_a))
    # payload card
    rows = []
    for i, (pal, label, content) in enumerate(PAYLOAD_ROWS):
        ry = cy0 + 62 + i * 28
        st, _, _ = PASTEL[pal]
        rows.append(f'<path d="{rr_path(458, ry - 15, 62, 21, 6, 0.5, seed=80 + i)}" fill="{st}" stroke="none"/>')
        rows.append(text(489, ry + 0.5, label, 11.5, INK2, anchor="middle", extra='letter-spacing="0.04em"'))
        rows.append(text(532, ry, content, 13.2, "#343a40"))
    o.append(index_card(442, cy0, 880, ch, "idx-payload", "Payload · what makes one record", "\n".join(rows)))
    # assets card
    lines = []
    for i, (k, v) in enumerate(ASSET_LINES):
        lines.append(rich_text(1360, cy0 + 61 + i * 23, [
            {"t": k, "size": 13.2, "fill": INK2},
            {"t": "  " + v, "size": 13.2, "fill": "#343a40"},
        ]))
    o.append(index_card(1342, cy0, 566, ch, "idx-assets", "Where the originals live", "\n".join(lines)))
    o.append("</g>")

    # connector 2 → 3
    o.append(arrow(1000, 848, 1000, 880, sw=2.8, seed=62, head_len=12))
    o.append(text(1014, 871, "top-k search reads this collection", 13.5, MUTED))

    # ---------------- zone 3 · retrieval ----------------
    o.append('<g class="zone" id="zone-retrieve">')
    o.append(f'<path class="zone-bg" d="{rr_path(ZONE_X, Z3_Y, ZONE_W, Z3_H, 22, 1.6, seed=41)}" fill="{zone_fill("violet")}"/>')
    o.append(f'<path class="zone-outline" d="{rr_path(ZONE_X, Z3_Y, ZONE_W, Z3_H, 22, 2.0, seed=44)}" fill="none" '
             f'stroke="{INK}" stroke-width="2.7" stroke-linejoin="round"/>')
    o.append(zone_header(92, 898, "02", "Retrieval", "· online · per question · the cheap half",
                         VIOLET_D, "the same embedding model reads the question"))
    for i, t in enumerate(TILES_RET):
        o.append(tile(TILE_X[i], T3_Y, t, CY3))
    for i in range(5):
        o.append(arrow(TILE_X[i] + 285, CY3, TILE_X[i] + 304, CY3, sw=2.1, seed=50 + i, head_len=7, curve=0.5, head_ang=28))
    o.append(sparkle(100, 1152, 8, "#ffd43b", sw=1.2))
    o.append(text(116, 1157, "Charts often rank just below prose — so the best chunk's page brings its figure along, and a visual is kept when it scores ≥ 0.9 × the top hit.", 14.5, VIOLET_D))
    o.append("</g>")

    # ---------------- observe strip ----------------
    o.append('<g class="card small" id="observe" data-step="observe" tabindex="0" role="button" aria-label="observability">')
    o.append(f'<path class="card-bg" d="{rr_path(60, 1190, 920, 58, 12, 0.9, seed=91)}" fill="#ffffff"/>')
    o.append(f'<path class="card-outline" d="{rr_path(60, 1190, 920, 58, 12, 1.2, seed=94)}" fill="none" stroke="{INK}" stroke-width="1.9"/>')
    o.append(text(78, 1210, "TRACED", 11, MUTED, extra='letter-spacing="0.08em"'))
    o.append(text(78, 1233, "OpenTelemetry spans → LangSmith, or data/traces.jsonl · retrieval.search · llm.stream · ingest.caption", 13.5, "#343a40"))
    o.append("</g>")
    o.append('<g class="card small" id="evaluate" data-step="evaluate" tabindex="0" role="button" aria-label="evaluation">')
    o.append(f'<path class="card-bg" d="{rr_path(1020, 1190, 920, 58, 12, 0.9, seed=101)}" fill="#ffffff"/>')
    o.append(f'<path class="card-outline" d="{rr_path(1020, 1190, 920, 58, 12, 1.2, seed=104)}" fill="none" stroke="{INK}" stroke-width="1.9"/>')
    o.append(text(1038, 1210, "CHECKED", 11, MUTED, extra='letter-spacing="0.08em"'))
    o.append(text(1038, 1233, "73-question eval set · 22 simple · 22 visual · 12 relationship · 13 missing · 4 cross-document", 13.5, "#343a40"))
    o.append("</g>")

    # ---------------- examples ----------------
    o.append(text(92, 1284, "HOW IT IS USED — four questions from the 73-question eval set", 15, MUTED, extra='letter-spacing="0.04em"'))
    ex_y, ex_h, ex_w, ex_gap = 1296, 186, 455, 20
    for i, ex in enumerate(EXAMPLES):
        x = 60 + i * (ex_w + ex_gap)
        st, _, _ = PASTEL[ex["pal"]]
        seed = 200 + i * 7
        o.append(f'<g class="example" id="{ex["key"]}" data-step="{ex["key"]}" tabindex="0" role="button" aria-label="{esc(ex["tag"])}">')
        o.append(f'<path class="ex-bg" d="{rr_path(x, ex_y, ex_w, ex_h, 20, 1.3, seed=seed)}" fill="{zone_fill(ex["pal"])}"/>')
        o.append(f'<path class="ex-outline" d="{rr_path(x, ex_y, ex_w, ex_h, 20, 1.6, seed=seed + 3)}" fill="none" stroke="{INK}" stroke-width="2.5"/>')
        o.append(text(x + 22, ex_y + 33, ex["tag"], 13.5, INK2, extra='letter-spacing="0.05em"'))
        # icon badge top right
        icx, icy = x + ex_w - 44, ex_y + 40
        o.append(f'<path d="{ell_path(icx, icy, 22, 22, 1.0, seed=seed + 5)}" fill="#ffffff" stroke="{INK}" stroke-width="1.9"/>')
        o.append(f'<g transform="translate({icx} {icy})" fill="none" stroke="{INK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICON_EX[ex["icon"]]}</g>')
        for li, line in enumerate(ex["q"]):
            o.append(text(x + 22, ex_y + 64 + li * 22, line, 16, "#343a40"))
        # answer + citation
        spans = [{"t": ex["a"], "size": 27, "fill": INK2}]
        if ex.get("cite"):
            spans.append({"t": ex["cite"], "size": 17, "fill": "#343a40", "dx": 8})
        o.append(rich_text(x + 22, ex_y + 133, spans))
        o.append(text(x + 22, ex_y + 165, ex["note"], 12.5, "#343a40"))
        o.append("</g>")

    # footer
    o.append(text(92, 1518, "Source: multimodal-RAG/apps — pdf_extract · caption · vectorstore · ingest · rag · api · telemetry     ·     55 points in multimodal_rag (2 PDFs)", 12, SOFT))

    o.append('<g id="fx"></g>')
    o.append("</svg>")
    return "\n".join(o)


ICON_EX = {}


def load_example_icons():
    from rough import ICONS
    ICON_EX.update({k: ICONS[k] for k in ("pie", "table", "people", "missing")})


if __name__ == "__main__":
    svg = build()
    (HERE / "architecture.svg").write_text(svg)
    print("svg bytes:", len(svg))
