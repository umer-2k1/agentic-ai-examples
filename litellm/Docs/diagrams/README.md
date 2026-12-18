# LiteLLM Gateway Diagram

Hand-drawn whiteboard-style diagram, inspired by the sketch explainer style of the reference image: dotted paper, Virgil handwriting, thick wobbly outlines, pastel diagonal hatching and a blue marker underline.

## Files

| File | Use |
|---|---|
| `litellm-gateway.png` | 2x raster preview for GitHub, slides and quick look |
| `litellm-gateway.svg` | Vector preview, Virgil font embedded, 1960 × 1110 |
| `litellm-gateway.excalidraw` | Editable scene; open at [excalidraw.com](https://excalidraw.com) |

## What it shows

- **Title:** "One SDK for every model: LiteLLM as your smart gateway"
- **Top yellow box:** your app uses one SDK, one schema and one bill.
- **Green LiteLLM hub:** smart middleware between your app and every model.
  - Smart routing: task goes to the best model
  - Retries and automatic fallback
  - Cache: Redis or local
  - Cost tracking and cost per call
  - Guardrails: PII masking and prompt injection
  - Load balancing and model swap through config
- **Provider boxes:** OpenAI, Anthropic, Gemini, DeepSeek and OpenRouter as the alternate gateway.

## Style notes

| Property | Value |
|---|---|
| Background | white with light dot grid |
| Font | Virgil / Excalifont handwritten |
| Roughness | 1, hand-drawn outline plus light sketch pass |
| Corner radius | 15 to 27 px |
| Fill | pastel diagonal hatching on white |
| Title underline | `#4dabf7`, 8 px |
| Accent fills | yellow `#ffec99`, green `#b2f2bb`, violet `#d0bfff`, orange `#ffd8a8`, blue `#a5d8ff`, cyan `#c5f6fa` |

## Editing

Open `litellm-gateway.excalidraw` in Excalidraw. Elements are separate shapes and text, so you can change labels, add a provider box or move arrows. Paths and fills in the SVG preview were generated from the same layout. If you need to regenerate all three files, edit the layout constants and run the generator again.
