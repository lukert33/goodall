# Goodall in the AI Transcript Ecosystem

*Last updated: December 10, 2026 (UTC)*

This report maps the late-2026 ecosystem of tools around AI agent transcripts and places **goodall** within it, with a focus on where goodall fills a genuine gap versus where expanding its scope would reproduce well-subscribed tools. Styled with the shared theme in [mermaid-theme.md](mermaid-theme.md).

---

## 1. The End-to-End Transcript Pipeline

Tools in the AI transcript space cluster into four core stages. Goodall spans **Capture & Context**, **Attribution & Timeline**, and **Privacy, Redaction & Sharing**, with an intentionally thin **Analysis** surface that hands off to dedicated research tools like **Inspect Scout**.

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
    subgraph L1["1. Capture & Context"]
        direction TB
        c_native("Built-in Agent Logs & OTel<br/>Claude Code, Codex, Antigravity,<br/>Cursor, Copilot, OpenCode"):::external
        c_git("Git-Linked Recorders<br/>Entire (~5.3k stars),<br/>git-ai (~3k stars)"):::external
        c_local("Local Session Archivers<br/>SpecStory (200k+ installs),<br/>claude-trace, coding.sh"):::external
        c_desktop("Off-Agent Desktop Context<br/>ActivityWatch (~20k stars),<br/>Screenpipe (~22k stars), Dayflow"):::external
        c_goodall("GOODALL CAPTURE<br/>Work blocks + prompt gate,<br/>verbatim multi-app copies,<br/>OTel receiver, ActivityWatch,<br/>human Notes & Marked Mistakes"):::goodall
    end

    subgraph L2["2. Attribution & Timeline"]
        direction TB
        a_git("Code-Only Provenance<br/>git-ai, entire blame,<br/>Agent Trace spec, GitClear"):::external
        a_prose("Prose-Only Provenance<br/>Grammarly Authorship,<br/>Draftback, C2PA"):::external
        a_goodall("GOODALL TIMELINE<br/>Privacy-safe SQLite timeline,<br/>versioned human/ai/harness rules,<br/>stable event addresses,<br/>code + prose + off-agent"):::goodall
    end

    subgraph L3["3. Privacy, Redaction & Sharing"]
        direction TB
        p_scan("Secret & PII Engines<br/>betterleaks, TruffleHog,<br/>Presidio (~12.3k stars), GLiNER"):::external
        p_donate("Consumer GDPR Donation<br/>PORT / OSD2F, AI-TRACE,<br/>Open Humans"):::external
        p_scrape("Public Scraping / Lab Silos<br/>SWE-chat (Entire + Presidio),<br/>Anthropic Insights (Clio)"):::external
        p_goodall("GOODALL EXPORT<br/>Local-only raw records,<br/>version-stamped exports,<br/>Scout export + v0 redaction<br/>(tiered release planned)"):::goodall
    end

    subgraph L4["4. Analysis & Scanning"]
        direction TB
        an_safety("AI Safety & Eval Scanners<br/>Inspect Scout, Transect,<br/>Docent, Kura / Clio"):::outcome
        an_dev("Dev Self-Reflection & Metrics<br/>Claude /insights, ccusage (~19k),<br/>AgentsView, agent-insights"):::external
        an_prod("Prod Observability & Evals<br/>Langfuse (~38.5k), LangSmith,<br/>Arize Phoenix (~12.5k),<br/>Braintrust, Promptfoo, DeepEval"):::external
        an_goodall("GOODALL LAYERS<br/>Factual: document_fidelity,<br/>where_caught<br/>Judgmental: work_block_summary"):::goodallSoft
    end

    c_native --> c_goodall
    c_desktop --> c_goodall
    c_goodall --> a_goodall
    a_goodall --> p_goodall
    a_goodall --> an_goodall
    an_goodall --> p_goodall
    p_goodall --> an_safety

    c_native --> c_git --> p_scrape --> an_safety
    c_native --> c_local --> an_dev
    c_native --> an_dev
    c_git --> a_git
    p_scan -.-> p_goodall
    p_scan -.-> p_scrape

    subgraph key["Key"]
        direction LR
        k1(" ") -->|"Direct data / pipeline flow"| k2(" ")
        k3(" ") -.->|"Optional / composable building block"| k4(" ")
    end

    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef goodallSoft fill:#e9f5ee,stroke:#2d6a4f,stroke-width:1.5px,color:#1b4332
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
    style k1 fill:none,stroke:none
    style k2 fill:none,stroke:none
    style k3 fill:none,stroke:none
    style k4 fill:none,stroke:none
```

---

## 2. Ecosystem Map by User & Trust Boundary

Most transcript tools fail to serve **independent open-world AI evaluation** not because they lack features, but because they are built for a different user and trust boundary:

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
flowchart TD
    root("AI Transcript Ecosystem (Late 2026)"):::external

    root --> dev("Individual Developer<br/>Self-Reflection & Cost<br/>(Local or Vendor-Hosted)"):::external
    root --> team("Engineering Teams &<br/>Git Provenance<br/>(Repo / Cloud SaaS)"):::external
    root --> prod("Production App<br/>Observability & CI Evals<br/>(SDK / OTel / Cloud)"):::external
    root --> safety("AI Safety & Open-World<br/>Eval Research<br/>(Independent & Lab-Run)"):::outcome

    dev --> d1("Claude Code /insights<br/>Built-in Haiku/Sonnet friction report<br/>(sends excerpts to Anthropic API)"):::external
    dev --> d2("ccusage (~19k) & claudelytics<br/>Local token & cost metrics only"):::external
    dev --> d3("SpecStory (200k+ installs)<br/>Local Markdown history + optional cloud"):::external
    dev --> d4("AgentsView, cass, agent-insights<br/>Local search & sprint retros"):::external

    team --> t1("Entire (~5.3k stars, $60M seed)<br/>Git checkpoints, commit-tied,<br/>inline redaction, pushes to remote"):::external
    team --> t2("git-ai (~3k) & Agent Trace spec<br/>Line-level code blame in Git Notes"):::external
    team --> t3("GitClear, DX ($1B), LinearB,<br/>Swarmia, Jellyfish, Cursor/Copilot APIs<br/>Macro churn, DORA, seat ROI"):::external

    prod --> pr1("Langfuse (~38.5k), Arize Phoenix (~12.5k),<br/>Opik (~20k), Laminar (~3.5k)<br/>OTel traces + HITL annotation queues"):::external
    prod --> pr2("LangSmith (+ Polly / Insights),<br/>Braintrust, W&B Weave<br/>Managed trace debugging & regression"):::external
    prod --> pr3("Promptfoo (~28k), DeepEval (~20k),<br/>Ragas (~16.5k)<br/>CI/CD trajectory & red-team tests"):::external

    safety --> s1("Lab-Mediated Analysis<br/>Anthropic Insights (Clio)<br/>250k-convo external pilot,<br/>aggregate clusters only (no raw traces)"):::external
    safety --> s2("Public Repo Scraping<br/>SWE-chat (17.8k sessions)<br/>Scrapes public Entire repos;<br/>misses abandoned work & non-code"):::external
    safety --> s3("Synthetic / Sandboxed Evals<br/>Inspect AI, ControlArena,<br/>Petri, Bloom, Harbor, DELEGATE-52"):::external
    safety --> s4("Research Transcript Scanners<br/>Inspect Scout, Transect, Docent, Kura<br/>Downstream scanning & visualization"):::outcome
    safety --> s_goodall("GOODALL<br/>Local-first open-world eval instrument:<br/>verbatim multi-app + off-agent context +<br/>marked mistakes + tiered researcher export"):::goodall

    s_goodall -->|"goodall export scout<br/>(and future tiered exports)"| s4

    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
```

---

## 3. Overlap Analysis: Where Goodall Is Unique vs. Where to Delegate

The central question: **is goodall reproducing a well-subscribed tool?**

**Short answer: No—not at its core.** No well-subscribed tool in late 2026 combines **(1) local-first verbatim multi-app capture (including abandoned sessions)**, **(2) off-agent desktop context**, **(3) human-marked mistakes split by review vs. downstream**, and **(4) user-controlled, privacy-preserving tiered export to independent researchers**.

However, **four adjacent areas already have strong, well-subscribed tools**. Building deeply into those areas would duplicate mature work.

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
    subgraph own["Goodall's Unique Core (Build & Protect)"]
        u1("Eval Account & Consent Boundary<br/>Dedicated macOS account, work blocks,<br/>prompt gate, pre-registered construct"):::goodall
        u2("Verbatim Multi-App + Off-Agent Record<br/>Claude, Codex, Antigravity (all sessions,<br/>kept or abandoned) + ActivityWatch"):::goodall
        u3("Privacy-Safe Derived Timeline<br/>Versioned human/ai/harness rules,<br/>no raw text, stable event addresses,<br/>code + prose/business docs"):::goodall
        u4("Human Ground Truth<br/>Immutable Notes & Marked Mistakes<br/>(caught at review vs. caught downstream)"):::goodall
        u5("Version-Stamped Tiered Export<br/>User-reviewed, ethics/GDPR-oriented<br/>sharing with independent researchers"):::goodall
    end

    subgraph delegate["Well-Subscribed Adjacent Tools (Integrate / Delegate)"]
        ext1("Deep Transcript Scanning & Viz<br/>Inspect Scout, Transect, Docent, Kura"):::outcome
        ext2("Personal Dev Analytics & Cost<br/>Claude /insights, ccusage, AgentsView"):::external
        ext3("Secret & PII Detection Engines<br/>betterleaks, TruffleHog, Presidio, GLiNER"):::external
        ext4("Git Rebase-Safe Line Blame<br/>git-ai, Agent Trace spec, Entire"):::external
        ext5("Desktop Activity Watchers<br/>ActivityWatch (already adopted)"):::external
    end

    u5 -->|"Export into"| ext1
    ext3 -.->|"Compose behind<br/>redaction policy"| u5
    ext5 -->|"Feeds raw context"| u2
    ext4 -.->|"Optional future<br/>provenance input"| u2
    u4 -.->|"Keep retros minimal:<br/>only enough to elicit<br/>Notes & Mistakes"| ext2

    subgraph key["Key"]
        direction LR
        k1(" ") -->|"Active integration / data flow"| k2(" ")
        k3(" ") -.->|"Planned / optional boundary"| k4(" ")
    end

    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
    style k1 fill:none,stroke:none
    style k2 fill:none,stroke:none
    style k3 fill:none,stroke:none
    style k4 fill:none,stroke:none
```

### Detailed Comparison Table

| Area | Closest Well-Subscribed Tools | What They Do Well | What They Miss (Why Goodall Still Matters) | Risk of Reproduction for Goodall |
| :--- | :--- | :--- | :--- | :--- |
| **Coding-agent session capture** | **Entire** (~5.3k stars, $60M seed), **SpecStory** (200k+ installs), **coding.sh** | Multi-agent hooks, Git checkpoints (`Entire`), readable Markdown history (`SpecStory`), built-in `betterleaks` scrubbing. | `Entire` is commit-tied (drops abandoned work), edits/redacts raw copies, omits Claude subagents, and pushes to Git remotes by default. `SpecStory` converts to lossy Markdown. Neither captures off-agent work or non-code workflows. | **Low** at core capture, **Medium** if adding many new coding IDEs—could optionally ingest `Entire` (local-only) or `agent-trace` for long-tail agents. |
| **Off-agent human context** | **ActivityWatch** (~20k stars), **Screenpipe** (~22k stars), **Dayflow**, **Pieces** | Continuous local desktop/window/URL (`ActivityWatch`) or OCR/audio (`Screenpipe`). | Standalone trackers know nothing about agent sessions, work blocks, actor labels, or research export. | **Zero**—goodall already delegates this to `ActivityWatch` rather than building its own watcher. |
| **Human vs. AI attribution** | **git-ai** (~3k stars, Apache-2.0), **Entire blame**, **GitClear**, **Agent Trace spec** | Line-level code authorship surviving git rebases/squashes (`git-ai`), macro code churn (`GitClear`). | Code-only; blind to prose/strategy docs outside git, blind to `harness` vs `ai` vs `human` inside transcripts, and blind to off-agent time. | **Medium** if goodall builds complex git-rebase line tracking; **Low** for transcript-level actor labels and `document_fidelity`. |
| **Redaction & secret scanning** | **betterleaks** (~3k stars), **TruffleHog** (~30k), **Presidio** (~12.3k), **GLiNER-PII**, **DataFog** | Battle-tested secret regex/entropy validation (`betterleaks`, `TruffleHog`) and local NLP PII detection (`Presidio`, `GLiNER`). | None provide a complete user-reviewed, version-stamped, multi-tier research export workflow (local raw → redacted public vs. vetted 1:1 researcher enclave). | **High** if goodall hand-rolls custom secret/PII scanners beyond v0. Compose proven local engines behind goodall's versioned `redaction_policy`. |
| **Data donation & real-world research datasets** | **SWE-chat** (17.8k sessions), **Anthropic Insights / Clio** (250k-convo external pilot), **PORT / OSD2F**, **AI-TRACE** | Scale (`SWE-chat`, `Anthropic Insights`); GDPR/IRB client-side selective consent (`PORT`, `AI-TRACE`). | `SWE-chat` only sees public GitHub repos that opted into Entire (selection bias, no abandoned sessions, no non-code). `Anthropic Insights` is lab-controlled with zero raw trace access. `PORT`/`AI-TRACE` only parse consumer GDPR exports, not local agent workflows. | **None**—this is the exact "delicate coordination problem" gap goodall is stepping into. |
| **Transcript scanning & AI safety analysis** | **Inspect Scout** (~100 stars, UK AISI + Meridian Labs), **Transect**, **Docent** (~150 stars, Transluce), **Kura** (~550 stars) | Scalable LLM + grep scanners over Parquet/DuckDB (`Inspect Scout`, which already has a native Claude Code source connector), multi-day timeline distillation (`Transect`), rubric refinement & DQL + LLM Reading Plans (`Docent`), Clio-style clustering (`Kura`). | Downstream analysis tools—they do not solve local-first capture, eval-account isolation, off-agent ActivityWatch correlation, or human-marked review-vs-downstream mistakes. | **High** if goodall builds a general-purpose transcript scanner or rich analysis UI. Keep goodall's analysis layers focused on its unique signals (`document_fidelity`, `where_caught`) and export to Scout / Docent. |
| **Developer self-reflection & insights** | **Claude Code `/insights`** (built-in), **ccusage** (~19k stars), **AgentsView**, **npow/agent-insights**, **retro-skill** | Instant friction reports and `CLAUDE.md` suggestions (`/insights`), fast local token/cost dashboards (`ccusage`), full-text local search (`AgentsView`, `cass`). | Optimized for individual coding productivity (and `/insights` sends excerpts to Anthropic's API), not pre-registered open-world evals, mistake causality, or independent research sharing. | **High** if goodall chases general developer productivity dashboards. Keep `work_block_summary` focused strictly on what helps a contributor review work blocks and mark mistakes/notes. |

---

## 4. Related Work Cross-Reference

Primary-source verification of these late-2026 ecosystem developments is tracked in [docs/research/related-work.md](../../../research/related-work.md) (see `goodall-op3u`, "Verify and fold late-2026 AI transcript ecosystem tools into docs/research/related-work.md").
