# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Delegated: static HTML/CSS/JS with no build step, served by GitHub Pages from the `causaops` repo (`site/`). Chosen because the site replays recorded results and needs no server; it stays free, fast and reproducible. The live trace viewer (`src/causaops_api/`, FastAPI) remains the local tool.

## Users

Updated 2 Dec 2026 after owner feedback that the first site had too much text:

- **Everyone who lands on it:** recruiters, non-technical visitors, and engineers from other fields. They must understand **what CausaOps does within about 5 seconds**, without knowing Kubernetes.
- **AI/ML engineers** (including technical hiring managers) still need the depth: methods, evaluation rigour, ablations, failures and source files. That depth is one click or scroll away, not on the first screen.

## Product Purpose

CausaOps is a local AI agent that investigates Kubernetes incidents and names the faulty object and root cause, using read-only tools. It runs Gemma 4 E4B (4-bit, llama.cpp) on an 8 GB laptop GPU. It is evaluated on the public Cloud-OpsBench benchmark with a protocol written before the runs. The website exists so an engineer can understand, inspect and verify the work in minutes without installing anything.

## Positioning

A small, local, free model, measured honestly: a pre-registered protocol with dated amendments, deterministic runs, a one-time held-out exam, paired significance tests, and failures reported as prominently as gains. It also has a verifier-based "confident / not sure" signal that was frozen before the exam it is judged on.

## Operating Context

Visitors arrive from GitHub, a CV, a portfolio site or LinkedIn, on desktop or phone. They read the headline numbers, watch or replay one real investigation, open the case browser, and follow links into `docs/RESULTS.md`, `docs/02_eval_protocol.md` and the code.

## Capabilities and Constraints

- v1 investigates **recorded** benchmark incidents (state snapshots), not live clusters. Connecting to live clusters is future work.
- Final exam, test150, run once (amendment A9): deployed config **JRA 0.473 (95% CI 0.393–0.553)**, submit 1.00, valid actions 1.00, ECR 0.287. "Before" (spike config R3): 0.407 (0.327–0.487), submit 0.847, valid 0.914, ECR 0.213. Paired: 19 vs 9 cases, net +10, exact McNemar p = 0.087; ECR +0.073 (95% CI 0.013–0.14).
- Abstention, out of sample: 0.711 accuracy at 60% coverage, 0.787 at 50%.
- Known weakness: admission faults 0/13. Code-defect cases are excluded from the dev and test splits.
- The published reference (GPT-5 0.68 JRA on Online Boutique, all categories) is not directly comparable; any comparison must state this.
- Fine-tuning (Kaggle SFT) is v2 and not yet done; the data is prepared.

## Brand Commitments

- 2 Dec 2026: the owner released the visual direction ("you can switch to another design"). The Jruva system below is no longer binding. 3D and animation are explicitly welcome.
- Former visual reference: the **Jruva** project's colour and type system (`Projects/chatbot/frontend/src/app/globals.css`): warm paper canvas `#FAF5F0` with a warm dark mode `#1A1715`, terracotta accent `#B46C55`, Newsreader serif for display, Plus Jakarta Sans for text, JetBrains Mono for code and data.
- Links: GitHub repo `https://github.com/jasirjru/causaops` and the owner's portfolio `https://jasirjru-portfolio.vercel.app` (being redesigned).

## Evidence on Hand

- Recorded traces for every case in `runs/T150-F2/traces/` and `runs/T150-R3/traces/` (exported as compact JSON for the site).
- `runs/*/eval_summary.json`, `runs/compare_*.json`, `runs/abstention_offline.json`, `docs/RESULTS.md` (generated, not hand-typed).
- No demo video exists yet. No testimonials, users or deployments exist: never imply them.

## Product Principles

1. Every number on the site traces to a file in the repo.
2. Show real recorded behaviour, including mistakes, never mock-ups.
3. Failures and limits get the same prominence as gains.
4. An engineer should be able to verify the core claim in 15 minutes.

## Accessibility & Inclusion

WCAG 2.2 AA contrast in both themes, fully keyboard-operable replay and browser, motion that respects `prefers-reduced-motion`, and usable on a phone.
