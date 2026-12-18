# LiteLLM Gateway Diagram

Hand-drawn whiteboard-style diagram, inspired by the sketch explainer style of the reference image: dotted paper, Virgil handwriting, thick wobbly outlines, pastel diagonal hatching and a blue marker underline.

## Files

| File | Use |
|---|---|
| `litellm-gateway.excalidraw` | Primary editable scene; open at [excalidraw.com](https://excalidraw.com) |
| `litellm-gateway.png` | 2x raster preview for GitHub, slides and quick look (3920 × 2220) |
| `litellm-gateway.svg` | Vector preview, Virgil font embedded, 1960 × 1110 |
| `litellm-gateway.html` | Optional interactive version: click tasks, providers and feature tiles to watch a packet route through LiteLLM. |

## What it shows

- **Headline:** "Every request. The right model. Automatically."
- **Subtitle:** "LiteLLM — Smart routing across 100+ LLMs through one unified API"
- **Top yellow box:** your app uses one SDK, one schema and one bill.
- **Green LiteLLM hub:** smart middleware between your app and every model, with the black `LL` badge.
  - Smart routing: task goes to the best model
  - Retries and automatic fallback
  - Cache: Redis or local
  - Cost tracking and cost per call
  - Guardrails: PII masking and prompt injection
  - Load balancing and model swap through config
- **Four provider boxes:** OpenAI, Anthropic, Gemini and DeepSeek, each with its proper brand logo on a white sticker badge.

## Visual details

- Colored hand-drawn icon badges inside the six feature tiles.
- White sketch circles behind the provider logos so brand marks pop from the hatching.
- Small colored sparkle doodles near the headline.
- Blue marker underline under the headline, green subtitle.

## Interactive page (optional)

Open `litellm-gateway.html` in a browser:

- Click a **task chip** (fast answer, write code, compare options, draft email, summarize, describe image) to fire a packet from the app box, through the LiteLLM hub tiles, to the selected provider.
- Click an **Auto tour** button to play all task routes in sequence.
- Click or hover a **provider** to see what LiteLLM does for that provider.
- Click or hover a **feature tile** inside the hub to see that capability explained.
- Keyboard support: Tab to a provider or feature tile and press Enter or Space.

## Style notes

| Property | Value |
|---|---|
| Background | white with light dot grid |
| Font | Virgil / Excalifont handwritten |
| Roughness | 1, hand-drawn outline plus light sketch pass |
| Fill | pastel diagonal hatching on white |
| Title underline | `#4dabf7`, 8 px |
| Accent fills | yellow `#ffec99`, green `#b2f2bb`, violet `#d0bfff`, orange `#ffd8a8`, blue `#a5d8ff`, cyan `#c5f6fa` |
| Brand marks | OpenAI knot, Anthropic mark, Gemini spark, DeepSeek whale |

## Editing in Excalidraw

Open `litellm-gateway.excalidraw` in Excalidraw. Shapes, text, feature icons, sparkles and brand logos are separate elements. Embedded images use SVG data URLs and stay inside the scene file, so no extra asset folder is needed.
