# Goodall Shared Mermaid Theme & Conventions

*Last updated: December 10, 2026 (UTC)*

A reusable visual standard for Mermaid diagrams across goodall documentation, strategy briefs, pitch materials, and the public site. The machine-readable config lives beside this file in [mermaid-theme.json](mermaid-theme.json).

---

## 1. Visual Conventions

1. **Generous breathing room:** `flowchart.padding: 20`, `nodeSpacing: 45`, `rankSpacing: 60`, and `subGraphTitleMargin: { top: 10, bottom: 16 }`. Keep node copy to 2–4 short lines.
2. **Rounded rectangles by default:** Use `id("...")` instead of sharp `id["..."]` for standard nodes so diagrams feel calm and editorial.
3. **Uniform arrow heads:** Use standard `-->` for all primary flows. Avoid mixing thick (`==>`) and thin (`-->`) arrows, which produces mismatched arrowheads. Only use dashed (`-.->`) for indirect/optional/feedback flows, and include a compact **Key** subgraph whenever two arrow styles appear in the same diagram.
4. **Curved connectors:** `curve: "basis"` for smoother, less cluttered routing.
5. **Restrained, semantic color palette:**
   - **Goodall (primary):** Deep forest green (`#1b4332` fill, `#2d6a4f` border, `#ffffff` text) — reserved strictly for goodall itself.
   - **Goodall (secondary / detail):** Soft sage (`#e9f5ee` fill, `#2d6a4f` border, `#1b4332` text) — for goodall exports, strengths, or supporting notes.
   - **External / complementary tools:** Clean white card (`#ffffff` fill, `#94a3b8` border, `#1e293b` text).
   - **Research / safety outcomes:** Deep slate-blue (`#1e3a5f` fill, `#3b82f6` border, `#ffffff` text).
   - **Subgraphs:** Pale slate (`#f8fafc` fill, `#cbd5e1` border, `#334155` title).

---

## 2. Copy-Paste Frontmatter (For Markdown / GitHub)

Paste this block at the top of any `mermaid` code fence:

```yaml
---
config:
  theme: base
  themeVariables:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "14px"
    primaryColor: "#ffffff"
    primaryTextColor: "#1e293b"
    primaryBorderColor: "#94a3b8"
    lineColor: "#64748b"
    secondaryColor: "#f8fafc"
    tertiaryColor: "#f8fafc"
    clusterBkg: "#f8fafc"
    clusterBorder: "#cbd5e1"
    edgeLabelBackground: "#ffffff"
  flowchart:
    curve: basis
    padding: 20
    nodeSpacing: 45
    rankSpacing: 60
    subGraphTitleMargin:
      top: 10
      bottom: 16
---
```

And append these shared `classDef` lines at the bottom of the diagram:

```text
    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef goodallSoft fill:#e9f5ee,stroke:#2d6a4f,stroke-width:1.5px,color:#1b4332
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
```

---

## 3. Using the Standalone JSON Config

Pass [mermaid-theme.json](mermaid-theme.json) to `mermaid-cli` (`mmdc`) when exporting SVG or PNG assets:

```bash
mmdc -c mermaid-theme.json -i diagram.mmd -o diagram.svg
```

Or pass its contents directly to `mermaid.initialize(...)` when rendering diagrams on `site/`.

---

## 4. Live Swatch Preview

```mermaid
---
config:
  theme: base
  themeVariables:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "14px"
    primaryColor: "#ffffff"
    primaryTextColor: "#1e293b"
    primaryBorderColor: "#94a3b8"
    lineColor: "#64748b"
    secondaryColor: "#f8fafc"
    tertiaryColor: "#f8fafc"
    clusterBkg: "#f8fafc"
    clusterBorder: "#cbd5e1"
    edgeLabelBackground: "#ffffff"
  flowchart:
    curve: basis
    padding: 20
    nodeSpacing: 45
    rankSpacing: 60
    subGraphTitleMargin:
      top: 10
      bottom: 16
---
flowchart LR
    subgraph palette["Shared Semantic Classes"]
        g("Goodall Primary<br/>:::goodall"):::goodall
        gs("Goodall Output / Detail<br/>:::goodallSoft"):::goodallSoft
        ex("External / Complementary Tool<br/>:::external"):::external
        oc("Research / Safety Outcome<br/>:::outcome"):::outcome
        g --> gs --> ex --> oc
    end

    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef goodallSoft fill:#e9f5ee,stroke:#2d6a4f,stroke-width:1.5px,color:#1b4332
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
```
