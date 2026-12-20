#!/usr/bin/env python3
"""Build the editable Excalidraw scene for the multimodal RAG architecture diagram."""

from __future__ import annotations

import base64
import json
import random
import time
from pathlib import Path

from build_svg import (ASSET_LINES, EXAMPLES, PAYLOAD_ROWS, TILE_CX, TILE_H, TILE_W, TILE_X,
                       T1_Y, T3_Y, CY1, CY3, ZONE_X, ZONE_W, Z1_Y, Z1_H, Z2_Y, Z2_H, Z3_Y, Z3_H,
                       TILES_ING, TILES_RET, W, H)
from rough import INK, INK2, MUTED, SOFT, GREEN_D, CYAN_D, VIOLET_D, PASTEL, ICONS

HERE = Path(__file__).parent
NOW = str(int(time.time() * 1000))


def sd() -> int:
    return random.randint(1, 2**31 - 1)


def w_est(s: str, size: float) -> float:
    return len(s) * size * 0.5


class Scene:
    def __init__(self) -> None:
        self.els: list[dict] = []
        self.files: dict[str, dict] = {}
        self.n = 0

    def _id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}-{self.n:03d}"

    def add(self, e: dict) -> dict:
        e.setdefault("angle", 0)
        e.setdefault("version", 1)
        e.setdefault("versionNonce", sd())
        e.setdefault("isDeleted", False)
        e.setdefault("boundElements", None)
        e.setdefault("updated", 0)
        e.setdefault("link", None)
        e.setdefault("locked", False)
        self.els.append(e)
        return e

    def rect(self, x, y, w, h, fill="#ffffff", stroke=INK, sw=2.2, fill_style="solid", r=16, opacity=100):
        return self.add({
            "id": self._id("rec"), "type": "rectangle", "x": round(x, 1), "y": round(y, 1),
            "width": round(w, 1), "height": round(h, 1),
            "strokeColor": stroke, "backgroundColor": fill, "fillStyle": fill_style,
            "strokeWidth": sw, "strokeStyle": "solid", "roughness": 1, "opacity": opacity,
            "groupIds": [], "frameId": None, "roundness": {"type": 3} if r else None,
            "seed": sd(), "version": 1, "versionNonce": sd(), "isDeleted": False,
            "boundElements": None, "updated": 0, "link": None, "locked": False,
        })

    def ellipse(self, x, y, w, h, fill="#ffffff", stroke=INK, sw=2):
        return self.add({
            "id": self._id("ell"), "type": "ellipse", "x": round(x, 1), "y": round(y, 1),
            "width": round(w, 1), "height": round(h, 1),
            "strokeColor": stroke, "backgroundColor": fill, "fillStyle": "solid",
            "strokeWidth": sw, "strokeStyle": "solid", "roughness": 1, "opacity": 100,
            "groupIds": [], "frameId": None, "roundness": None, "seed": sd(),
        })

    def text(self, x, baseline, s, size, fill=INK2, align="left"):
        width = w_est(s, size)
        height = size * 1.25
        if align == "middle":
            x = x - width / 2
        elif align == "end":
            x = x - width
        y = baseline - size * 0.8
        return self.add({
            "id": self._id("tex"), "type": "text", "x": round(x, 1), "y": round(y, 1),
            "width": round(width, 1), "height": round(height, 1), "angle": 0,
            "strokeColor": fill, "backgroundColor": "transparent", "fillStyle": "solid",
            "strokeWidth": 1, "strokeStyle": "solid", "roughness": 1, "opacity": 100,
            "groupIds": [], "frameId": None, "roundness": None, "seed": sd(),
            "text": s, "originalText": s, "fontSize": size, "fontFamily": 1,
            "textAlign": "left", "verticalAlign": "top", "containerId": None,
            "autoResize": True, "lineHeight": 1.25,
        })

    def arrow(self, x1, y1, x2, y2, sw=2.5, color=INK, head=True, tail=False):
        dx, dy = x2 - x1, y2 - y1
        return self.add({
            "id": self._id("arr"), "type": "arrow", "x": round(x1, 1), "y": round(y1, 1),
            "width": round(abs(dx), 1), "height": round(abs(dy), 1), "angle": 0,
            "strokeColor": color, "backgroundColor": "transparent", "fillStyle": "solid",
            "strokeWidth": sw, "strokeStyle": "solid", "roughness": 1, "opacity": 100,
            "groupIds": [], "frameId": None, "roundness": {"type": 2}, "seed": sd(),
            "points": [[0, 0], [round(dx, 1), round(dy, 1)]], "lastCommittedPoint": None,
            "startBinding": None, "endBinding": None,
            "startArrowhead": "arrow" if tail else None,
            "endArrowhead": "arrow" if head else None, "elbowed": False,
        })

    def image_svg(self, x, y, w, h, svg: str):
        fid = f"a1000000-0000-4000-8000-{len(self.files)+1:012d}"
        data = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
        self.files[fid] = {"id": fid, "mimeType": "image/svg+xml", "dataURL": data,
                           "created": NOW, "lastRetrieved": NOW, "version": "1"}
        return self.add({
            "id": self._id("ima"), "type": "image", "x": round(x, 1), "y": round(y, 1),
            "width": w, "height": h, "angle": 0, "strokeColor": "transparent",
            "backgroundColor": "transparent", "fillStyle": "solid", "strokeWidth": 1,
            "strokeStyle": "solid", "roughness": 0, "opacity": 100, "groupIds": [],
            "frameId": None, "roundness": None, "seed": sd(), "version": 1,
            "versionNonce": sd(), "isDeleted": False, "boundElements": None,
            "updated": 0, "link": None, "locked": False, "status": "saved",
            "scale": [1, 1], "crop": None, "fileId": fid,
        })

    def icon(self, cx, cy, name, pal, d=48, white=False, stroke=2.4):
        st, _, _ = PASTEL[pal]
        fill = "#ffffff" if white else st
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
               f'<circle cx="32" cy="32" r="29" fill="{fill}" stroke="{INK}" stroke-width="{stroke}"/>'
               f'<g transform="translate(32 32)" fill="none" stroke="{INK}" stroke-width="2.5" '
               f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g></svg>')
        return self.image_svg(cx - d / 2, cy - d / 2, d, d, svg)

    def sparkle(self, cx, cy, r, color):
        k = 0.2 * r
        g = 14
        d = (f"M {g} {g - r:.1f} C {g + k:.1f} {g - 2 * k:.1f} {g + 2 * k:.1f} {g - k:.1f} {g + r:.1f} {g} "
             f"C {g + 2 * k:.1f} {g + k:.1f} {g + k:.1f} {g + 2 * k:.1f} {g} {g + r:.1f} "
             f"C {g - k:.1f} {g + 2 * k:.1f} {g - 2 * k:.1f} {g + k:.1f} {g - r:.1f} {g} "
             f"C {g - 2 * k:.1f} {g - k:.1f} {g - k:.1f} {g - 2 * k:.1f} {g} {g - r:.1f} Z")
        size = 28
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 28 28" width="28" height="28">'
               f'<path d="{d}" fill="{color}" stroke="{INK}" stroke-width="1.2" stroke-linejoin="round"/></svg>')
        return self.image_svg(cx - size / 2, cy - size / 2, size, size, svg)


def build_scene() -> dict:
    s = Scene()

    # ---------------- header ----------------
    s.text(80, 78, "Two pipelines. One index. Every answer grounded.", 50, "#111111")
    s.add({
        "id": "line-underline", "type": "line", "x": 86, "y": 98, "width": 1186, "height": 2, "angle": 0,
        "strokeColor": "#4dabf7", "backgroundColor": "transparent", "fillStyle": "solid",
        "strokeWidth": 8, "strokeStyle": "solid", "roughness": 1, "opacity": 86,
        "groupIds": [], "frameId": None, "roundness": {"type": 2}, "seed": sd(),
        "points": [[0, 0], [1186, 1]], "lastCommittedPoint": None, "startBinding": None,
        "endBinding": None, "startArrowhead": None, "endArrowhead": None,
        "version": 1, "versionNonce": sd(), "isDeleted": False, "boundElements": None,
        "updated": 0, "link": None, "locked": False,
    })
    s.text(80, 146, "Multimodal RAG — PDF text, tables and charts become one searchable Qdrant collection", 25, GREEN_D)
    s.sparkle(1372, 44, 10, "#ffd43b")
    s.sparkle(1416, 66, 8, "#4dabf7")
    s.sparkle(1450, 40, 7, "#9775fa")
    s.sparkle(1424, 98, 5, "#4dabf7")
    brand = s.text(1920, 62, "buildarc.ai", 22, "#111111", align="end")
    brand["link"] = "https://buildarc.ai"
    brand["opacity"] = 52

    # ---------------- promise box ----------------
    s.rect(690, 174, 620, 64, "#ffec99", INK, 2.5, "hachure", 20)
    s.text(1000, 216, "PDF in → 1 index · 1 query · cited answers", 25, INK2, align="middle")

    # ---------------- zone 1 ----------------
    s.rect(ZONE_X, Z1_Y, ZONE_W, Z1_H, "#b2f2bb", INK, 2.7, "hachure", 22)
    s.rect(92, 288, 54, 52, "#111111", "#111111", 1, "solid", 12)
    s.text(119, 323, "01", 22, "#ffffff", align="middle")
    s.text(162, 324, "Ingestion", 36, INK2)
    s.text(162 + 9 * 36 * 0.49 + 14, 324, "· offline · once per PDF · the slow, expensive half", 20, GREEN_D)
    s.text(1904, 321, "starts on upload or CLI", 14, MUTED, align="end")
    for i, t in enumerate(TILES_ING):
        x = TILE_X[i]
        s.rect(x, T1_Y, TILE_W, TILE_H, "#ffffff", INK, 2.2, "solid", 16)
        s.icon(x + 42, T1_Y + 43, t["icon"], t["pal"], 48)
        s.text(x + 76, T1_Y + 51, t["title"], 20, INK2)
        s.ellipse(x + TILE_W - 39.5, T1_Y + 14.5, 25, 25, "#ffffff", "#9aa4b2", 1.5)
        s.text(x + TILE_W - 27, T1_Y + 32, str(t["num"]), 13, "#5b6472", align="middle")
        for j, line in enumerate(t["lines"]):
            s.text(x + 18, T1_Y + 93 + j * 19.5, line, 13.1, "#343a40")
    for i in range(5):
        s.arrow(TILE_X[i] + 286, CY1, TILE_X[i] + 303, CY1, 2.2)
    s.sparkle(100, 542, 8, "#ffd43b")
    s.text(116, 547, "Vector charts are not images to PyMuPDF: get_drawings() clusters + labels → clip render at 200 dpi → a PNG the VLM can read.", 14.5, GREEN_D)

    # connector 1 → 2
    s.arrow(1000, 566, 1000, 598, 2.8)
    s.text(1014, 589, "writes 1 point per chunk", 13.5, MUTED)

    # ---------------- zone 2 ----------------
    s.rect(ZONE_X, Z2_Y, ZONE_W, Z2_H, "#c5f6fa", INK, 2.7, "hachure", 22)
    s.rect(92, 616, 64, 52, "#111111", "#111111", 1, "solid", 12)
    s.text(124, 651, "IDX", 19, "#ffffff", align="middle")
    s.text(172, 652, "Shared index", 36, INK2)
    s.text(172 + 12 * 36 * 0.49 + 14, 652, "· Qdrant Cloud · collection multimodal_rag · 384-d · cosine", 20, CYAN_D)
    s.text(1904, 649, "the only state both pipelines share", 14, MUTED, align="end")

    cy0, ch = 682, 146
    # vector card
    s.rect(92, cy0, 330, ch, "#ffffff", INK, 2, "solid", 14)
    s.text(110, cy0 + 29, "Vector · 384 floats", 17, INK2)
    s.text(110, cy0 + 62, "[ 0.021, −0.118, … , 0.044 ]", 14.5, "#343a40")
    s.text(110, cy0 + 90, "cosine similarity", 13.2, "#343a40")
    s.text(110, cy0 + 114, "one model for documents + questions", 13.2, "#343a40")
    # payload card
    s.rect(442, cy0, 880, ch, "#ffffff", INK, 2, "solid", 14)
    s.text(460, cy0 + 29, "Payload · what makes one record", 17, INK2)
    for i, (pal, label, content) in enumerate(PAYLOAD_ROWS):
        ry = cy0 + 62 + i * 28
        st, _, _ = PASTEL[pal]
        s.rect(458, ry - 15, 62, 21, st, st, 0.5, "solid", 6)
        s.text(489, ry + 1, label, 11.5, INK2, align="middle")
        s.text(532, ry, content, 13.2, "#343a40")
    # assets card
    s.rect(1342, cy0, 566, ch, "#ffffff", INK, 2, "solid", 14)
    s.text(1360, cy0 + 29, "Where the originals live", 17, INK2)
    for i, (k, v) in enumerate(ASSET_LINES):
        s.text(1360, cy0 + 61 + i * 23, k + "  " + v, 13.2, "#343a40")

    # connector 2 → 3
    s.arrow(1000, 848, 1000, 880, 2.8)
    s.text(1014, 871, "top-k search reads this collection", 13.5, MUTED)

    # ---------------- zone 3 ----------------
    s.rect(ZONE_X, Z3_Y, ZONE_W, Z3_H, "#d0bfff", INK, 2.7, "hachure", 22)
    s.rect(92, 898, 54, 52, "#111111", "#111111", 1, "solid", 12)
    s.text(119, 933, "02", 22, "#ffffff", align="middle")
    s.text(162, 934, "Retrieval", 36, INK2)
    s.text(162 + 9 * 36 * 0.49 + 14, 934, "· online · per question · the cheap half", 20, VIOLET_D)
    s.text(1904, 931, "the same embedding model reads the question", 14, MUTED, align="end")
    for i, t in enumerate(TILES_RET):
        x = TILE_X[i]
        s.rect(x, T3_Y, TILE_W, TILE_H, "#ffffff", INK, 2.2, "solid", 16)
        s.icon(x + 42, T3_Y + 43, t["icon"], t["pal"], 48)
        s.text(x + 76, T3_Y + 51, t["title"], 20, INK2)
        s.ellipse(x + TILE_W - 39.5, T3_Y + 14.5, 25, 25, "#ffffff", "#9aa4b2", 1.5)
        s.text(x + TILE_W - 27, T3_Y + 32, str(t["num"]), 13, "#5b6472", align="middle")
        for j, line in enumerate(t["lines"]):
            s.text(x + 18, T3_Y + 93 + j * 19.5, line, 13.1, "#343a40")
    for i in range(5):
        s.arrow(TILE_X[i] + 286, CY3, TILE_X[i] + 303, CY3, 2.2)
    s.sparkle(100, 1152, 8, "#ffd43b")
    s.text(116, 1157, "Charts often rank just below prose — so the best chunk's page brings its figure along, and a visual is kept when it scores ≥ 0.9 × the top hit.", 14.5, VIOLET_D)

    # ---------------- observe strip ----------------
    s.rect(60, 1190, 920, 58, "#ffffff", INK, 1.9, "solid", 12)
    s.text(78, 1210, "TRACED", 11, MUTED)
    s.text(78, 1233, "OpenTelemetry spans → LangSmith, or data/traces.jsonl · retrieval.search · llm.stream · ingest.caption", 13.5, "#343a40")
    s.rect(1020, 1190, 920, 58, "#ffffff", INK, 1.9, "solid", 12)
    s.text(1038, 1210, "CHECKED", 11, MUTED)
    s.text(1038, 1233, "73-question eval set · 22 simple · 22 visual · 12 relationship · 13 missing · 4 cross-document", 13.5, "#343a40")

    # ---------------- examples ----------------
    s.text(92, 1284, "HOW IT IS USED — four questions from the 73-question eval set", 15, MUTED)
    ex_y, ex_h, ex_w, ex_gap = 1296, 186, 455, 20
    for i, ex in enumerate(EXAMPLES):
        x = 60 + i * (ex_w + ex_gap)
        hatch_map = {"violet": "#d0bfff", "orange": "#ffd8a8", "blue": "#a5d8ff", "cyan": "#c5f6fa"}
        s.rect(x, ex_y, ex_w, ex_h, hatch_map[ex["pal"]], INK, 2.5, "hachure", 20)
        s.text(x + 22, ex_y + 33, ex["tag"], 13.5, INK2)
        s.icon(x + ex_w - 44, ex_y + 40, ex["icon"], "yellow", 44, white=True, stroke=2.0)
        for li, line in enumerate(ex["q"]):
            s.text(x + 22, ex_y + 64 + li * 22, line, 16, "#343a40")
        s.text(x + 22, ex_y + 133, ex["a"], 27, INK2)
        if ex.get("cite"):
            s.text(x + 22 + w_est(ex["a"], 27) + 8, ex_y + 133, ex["cite"], 17, "#343a40")
        s.text(x + 22, ex_y + 165, ex["note"], 12.5, "#343a40")

    s.text(92, 1518, "Source: multimodal-RAG/apps — pdf_extract · caption · vectorstore · ingest · rag · api · telemetry     ·     55 points in multimodal_rag (2 PDFs)", 12, SOFT)

    doc = {
        "type": "excalidraw", "version": 2, "source": "multimodal-rag-architecture",
        "elements": s.els, "appState": {"viewBackgroundColor": "#ffffff", "currentItemFontFamily": 1, "gridSize": 28, "gridModeEnabled": False},
        "files": s.files,
    }
    return doc


if __name__ == "__main__":
    doc = build_scene()
    out = HERE / "architecture.excalidraw"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    print("excalidraw elements:", len(doc["elements"]), "files:", len(doc["files"]), "bytes:", out.stat().st_size)
