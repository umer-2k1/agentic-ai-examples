# Diagrams

Six step-by-step diagrams, each in three formats. Plus the interactive, hand-drawn **architecture map**.

## Architecture map (interactive, hand-drawn)

`multimodal-rag-architecture` uses the whiteboard style of the LiteLLM gateway reference: dotted paper, Virgil handwriting, wobbly outlines, pastel diagonal hatching, a blue marker underline. Brand label: buildarc.ai.

**Open [`multimodal-rag-architecture.html`](multimodal-rag-architecture.html) in a browser.**

| File | Use |
|---|---|
| `multimodal-rag-architecture.html` | **interactive** — chips run the pipelines, tiles explain themselves, hover/click any node |
| `multimodal-rag-architecture.png` | 2× preview (4000 × 3088) |
| `multimodal-rag-architecture.svg` | vector preview, Virgil font embedded |
| `multimodal-rag-architecture.excalidraw` | editable scene for [excalidraw.com](https://excalidraw.com) |
| `_build/` | Python generator for the SVG, HTML and Excalidraw (no third-party deps). PNG is a 2× headless-Chrome render of the SVG |

What the diagram shows, **as two separate pipelines sharing one index**:

- **01 · Ingestion** — offline, once per PDF: Upload → Extract (PyMuPDF text, tables, images, vector drawings) → Normalise (chunks, markdown tables, PNG crops) → Caption (OpenRouter vision chain) → Embed (Qdrant Cloud Inference, 384-d) → Upsert (`multimodal_rag`).
- **IDX · Shared index** — Qdrant Cloud collection `multimodal_rag`: vector + payload (`modality`, `page`, `content`, `asset_path`, `bbox`), plus local `assets/`, `data/manifests/` and the caption cache.
- **02 · Retrieval** — online, per question: Question → Embed query → Top-k search → Select evidence → Route (vision LLM with original PNG, or text LLM) → streamed Answer with citations and evidence cards.
- **Traced / Checked** — OpenTelemetry spans to LangSmith (or `data/traces.jsonl`); 73-question eval set (22 simple, 22 visual, 12 relationship, 13 missing, 4 cross-document).
- **How it is used** — four worked questions: a chart, a number, a relationship, and one the document cannot answer.

Interactive controls:

- **Click a chip** — `NovaCore PDF` / `Siddiqui PDF` animate the ingestion pipeline and land the points in the index; the `Ask` chips animate a question through retrieval, with the real top-k scores and a route decision.
- **Click any tile, card or example** — read what that component does behind the scenes.
- **Auto tour** — plays a sequence of runs.
- Keyboard: Tab to any tile, press Enter or Space.

Rebuild after editing content:

```bash
cd multimodal-RAG/Docs/diagrams/_build
python3 build_svg.py && python3 build_html.py && python3 build_excalidraw.py
# PNG: headless Chrome screenshot of the SVG at 2000 × 1544, scale 2
# then rename architecture.* → multimodal-rag-architecture.* and copy one level up
```

---

| File | Format | Use |
|---|---|---|
| `*.png` | 2× raster | GitHub preview, slides, quick look |
| `*.svg` | vector, fonts embedded | zoom without blur, dark backgrounds |
| `*.excalidraw` | editable scene | drag into [excalidraw.com](https://excalidraw.com) and edit |
| `*.html` | interactive page | open in a browser (the architecture map) |

## The set

| File | Shows |
|---|---|
| `01-the-problem` | the four modalities and what text extraction loses |
| `02-ingestion-pipeline` | PDF → text / table / vision-summary → embed → store |
| `03-vector-store` | record anatomy: what is embedded vs what is metadata |
| `04-retrieval` | question → summary hit → load original → grounded answer |
| `05-generation-routing` | visual in top-k? text LLM vs vision LLM |
| `06-end-to-end` | the whole system in three zones |

## Editing

Open the `.excalidraw` file at excalidraw.com. Arrows are **bound** to their boxes: move a box and the arrows follow.

The step diagrams (01–06) use:

| Property | Value |
|---|---|
| Font | Helvetica / system sans (no handwriting) |
| Roughness | 0 (clean lines) |
| Corner radius | 14 px |
| Background | white |

The architecture map uses the whiteboard style:

| Property | Value |
|---|---|
| Font | Virgil (embedded WOFF2) |
| Roughness | 1 (hand-drawn outlines) |
| Fill | pastel diagonal hatching on white |
| Background | white with a light dot grid |
| Accent fills | yellow `#ffec99`, green `#b2f2bb`, cyan `#c5f6fa`, violet `#d0bfff`, orange `#ffd8a8`, blue `#a5d8ff` |
| Marker underline | `#4dabf7`, 8 px |
| Brand | buildarc.ai |

## Colour code

| Colour | Hex | Role |
|---|---|---|
| Blue | `#1971c2` | text |
| Green | `#2f9e44` | table |
| Orange | `#e8590c` | visual |
| Purple | `#7048e8` | models |
| Cyan | `#0c8599` | store / retrieval |
| Red | `#e03131` | what breaks |
| Amber | `#f08c00` | highlights, decisions |

Same colour = same role, in every diagram. Do not introduce a new colour without a new role.
