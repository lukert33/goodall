# From Wild Misalignment to Studyable Artifacts: High-Level Diagrams

*Last updated: December 10, 2026 (UTC)*

Three high-level diagrams framing **goodall** as the **privacy-preserving instrumentation bridge** that turns in-the-wild human–AI incidents into artifacts that independent researchers and incident investigators can study using the best existing analysis tools. Styled with the shared theme in [mermaid-theme.md](mermaid-theme.md).

---

## Diagram 1: The Journey from Wild Incidence to Studyable Artifacts

This view shows the full end-to-end chain and makes clear that **goodall owns the upstream bridge** (capture, context, human ground truth, and consent-gated export) while **complementing** mature downstream analysis and evaluation tools.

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
    subgraph S1["1. Incidence in the Wild"]
        inc("Real-World Human + AI Work<br/>Code, strategy docs, decisions<br/>over weeks or months.<br/>Misalignment, overreach, silent<br/>corruption, or oversight failure."):::external
    end

    subgraph S2["2. Local Capture & Context"]
        direction TB
        g_cap("GOODALL (Local-First)<br/>Verbatim multi-app transcripts<br/>(kept and abandoned sessions)<br/>+ Human Notes & Marked Mistakes<br/>(caught at review vs. downstream)"):::goodall
        aw("ActivityWatch<br/>Off-agent human context<br/>(apps, reading, research)"):::external
        aw --> g_cap
    end

    subgraph S3["3. The Privacy & Consent Bridge"]
        g_bridge("GOODALL TIMELINE & EXPORT<br/>Privacy-safe human / ai / harness timeline<br/>Version-stamped exports<br/>(v0 pattern redaction today;<br/>betterleaks / Presidio tiered release planned)"):::goodall
        t1("Public Export<br/>Heavily redacted traces<br/>+ factual metadata"):::goodallSoft
        t2("Vetted 1:1 Sharing (Planned)<br/>Richer, privacy-compliant<br/>case studies to named researchers"):::goodallSoft
        g_bridge --> t1
        g_bridge --> t2
    end

    subgraph S4["4. Investigation & Analysis"]
        direction TB
        scout("Inspect Scout & Transect<br/>Sparse behavior scanners &<br/>multi-day timeline distillation"):::external
        docent("Docent & Kura<br/>Failure-mode clustering &<br/>rubric-based reading plans"):::external
        humans("Independent Researchers &<br/>Incident Investigators<br/>AISIs, METR, academia,<br/>incident databases"):::outcome
        scout --> humans
        docent --> humans
    end

    inc --> g_cap
    g_cap --> g_bridge
    t1 --> scout
    t1 --> docent
    t2 --> scout
    t2 --> docent

    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef goodallSoft fill:#e9f5ee,stroke:#2d6a4f,stroke-width:1.5px,color:#1b4332
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
```

---

## Diagram 2: Three Complementary Paths from Wild Behavior to Evidence

No single mechanism gives researchers the whole picture of real-world AI behavior. This diagram shows how **goodall's contributor-owned open-world evals** complement the two existing large-scale paths (lab-mediated telemetry and public Git scraping).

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
    wild("Misalignment or Oversight Failure<br/>in Real-World Agent Use"):::external

    wild --> pathA("Path A: Lab-Mediated Telemetry<br/>(Anthropic Insights / Clio)"):::external
    wild --> pathB("Path B: Public Repo Scraping<br/>(Entire CLI -> SWE-chat)"):::external
    wild --> pathC("Path C: Contributor-Owned Open-World Evals<br/>(GOODALL + ActivityWatch)"):::goodall

    pathA --> limA("Strength: Massive scale (250k+ convos)<br/>Gap: Lab-controlled; researchers see<br/>aggregate clusters only, never raw traces"):::external
    pathB --> limB("Strength: Real coding traces at scale (17.8k sessions)<br/>Gap: Public code repos only; abandoned<br/>failures vanish; no off-agent or non-code context"):::external
    pathC --> limC("Strength: High-depth, contributor-controlled:<br/>kept + abandoned sessions, code + prose,<br/>off-agent context, review vs. downstream mistakes<br/>Gap: Small-N, requires contributor trust & redaction"):::goodallSoft

    limA --> inv("Researchers & Incident Investigators<br/>(Inspect Scout, Transect, Docent, Kura)"):::outcome
    limB --> inv
    limC -->|"goodall export scout<br/>(and future tiered exports)"| inv

    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef goodallSoft fill:#e9f5ee,stroke:#2d6a4f,stroke-width:1.5px,color:#1b4332
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
```

---

## Diagram 3: The Feedback Loop Between Open-World Incidents, Lab Evals, and Practice

This macro view shows how **goodall** closes the loop from messy real-world work to real-world safety improvements—both **directly** through empirical findings and incident investigations, and **in parallel** by informing sandboxed benchmarks and safety evals.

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
    subgraph real["In-the-Wild Reality"]
        work("Real Human + AI Work<br/>(Code, strategy, operations)"):::external
        goodall("GOODALL<br/>Local verbatim capture +<br/>off-agent context +<br/>marked mistakes +<br/>consent-gated export"):::goodall
        work --> goodall
    end

    subgraph study["Research & Incident Investigation"]
        tools("Transcript Analysis Tools<br/>Inspect Scout, Transect,<br/>Docent, Kura"):::external
        findings("Empirical Findings &<br/>Incident Artifacts<br/>Real failure modes, oversight<br/>gaps, reliance calibration"):::external
        tools --> findings
    end

    subgraph lab["Sandboxed Evals"]
        evals("Benchmarks & Safety Evals<br/>Inspect AI, ControlArena,<br/>Petri, Bloom, DELEGATE-52"):::external
    end

    outcomes("Better Oversight, Scaffolds,<br/>& Alignment Targets"):::outcome

    goodall -->|"Exported, redacted,<br/>version-stamped records"| tools
    findings -->|"Directly informs"| outcomes
    findings -->|"New failure modes &<br/>realistic task rubrics"| evals
    evals --> outcomes
    outcomes -.->|"Feedback into practice"| work

    subgraph key["Key"]
        direction LR
        k1(" ") -->|"Direct artifact / evidence flow"| k2(" ")
        k3(" ") -.->|"Longer-term feedback loop"| k4(" ")
    end

    classDef goodall fill:#1b4332,stroke:#2d6a4f,stroke-width:2px,color:#ffffff
    classDef external fill:#ffffff,stroke:#94a3b8,stroke-width:1.5px,color:#1e293b
    classDef outcome fill:#1e3a5f,stroke:#3b82f6,stroke-width:2px,color:#ffffff
    style k1 fill:none,stroke:none
    style k2 fill:none,stroke:none
    style k3 fill:none,stroke:none
    style k4 fill:none,stroke:none
```
