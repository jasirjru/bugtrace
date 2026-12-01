# Phase 2 verifier: offline replay on A7 traces (1 Dec 2026)

**Bottom line:** the verifier is a strong filter for wrong answers but a weak lever for JRA. Its four core flags mark 49 cases in A7-nomask, and 48 of them are wrong. Yet only about 11 of those wrong answers have even one half right (object or fault type). That's below the 12 cases Gate 2 (A7) needs. Worth one live run: the taxonomy and target-kind rules, because they are cheap. The connectivity-probe rule is better used as an abstention signal (Phase 4) than as a repair. Rule 4 (unsupported claims) found almost nothing and should not get a live run.

## Method

- Code: `src/causaops_spike/verifier.py` (pure, offline; reads only the trace and the benchmark's public contract) and `scripts/verifier_offline.py` (joins verifier flags to `eval_details.json`, the only place labels enter). Tests: `tests/test_verifier.py`.
- Data: recorded dev150 traces of **A7-nomask** (deployed config, JRA 0.427) and **A7-B1** (all Phase 1 fixes, JRA 0.373). Same 150 cases. Read-only. No model was run.
- "Wrong" means JRA = 0 as scored by `scripts/evaluate_run.py`. Precision is the share of flagged cases that are wrong, so this measures each rule as a filter for wrong answers.
- Output: `runs/verifier_offline/<run>.json` (per-rule table plus a per-case report).
- Reproduce: `python -I scripts/verifier_offline.py <main checkout>/runs/A7-nomask <main checkout>/runs/A7-B1`

### Flags

| Flag | Rule | Fires when |
|---|---|---|
| `port_invalid_failed_probe` | 1 (B2) | A failed `CheckServiceConnectivity` used a port that is not in the Service spec seen earlier |
| `port_noncounting_failed_probe` | 1 | A failed probe doesn't count as evidence: wrong port, **or no Service spec read before it** |
| `probe_on_rank1_object` | 1 | A non-counting failed probe targeted the service the agent then blamed at rank 1 |
| `name_confusion` | 2 (B6) | A pod lookup by bare service name returned NotFound. The resolver suggests the real pod name from earlier listings |
| `out_of_taxonomy` | 3 (B5) | Rank-1 root cause not in List A of `build_expected_output` |
| `out_of_split` | 3 | As above, or a `code_*` cause. Code-defect cases are not in dev150 (build plan 4.4) |
| `target_mismatch` | 3 | The root cause is in List A, but the object kind breaks its `(Requires Target: …)` tag |
| `unsupported_claim` | 4 (S4) | The summary cites a tool family not called, a quote not in any output, a K8s reason token not seen, or a port never seen |

## Results

Base: A7-nomask 86/150 wrong (0.573); A7-B1 94/150 wrong (0.627). "Cat-exp." is how many flagged cases you'd expect to be wrong from their categories' base rates alone. "Half right" counts wrong flagged cases with the object right (CA = 1) or the fault type right (FA = 1); that's the realistic headroom for a repair.

| Flag | A7-nomask flagged | wrong / right | precision | cat-exp. | half right (CA / FA) | A7-B1 flagged | wrong / right | precision | cat-exp. | half right (CA / FA) |
|---|---|---|---|---|---|---|---|---|---|---|
| port_invalid_failed_probe | 0 | — | — | — | — | 6 | 6 / 0 | 1.00 | 4.8 | 1 / 1 |
| port_noncounting_failed_probe | 31 | 27 / 4 | 0.87 | 27.0 | 2 / 2 | 32 | 32 / 0 | 1.00 | 28.8 | 2 / 4 |
| probe_on_rank1_object | 21 | 20 / 1 | 0.95 | 18.9 | 1 / 2 | 27 | 27 / 0 | 1.00 | 24.1 | 2 / 4 |
| name_confusion | 13 | 13 / 0 | 1.00 | 11.3 | 1 / 1 | 14 | 13 / 1 | 0.93 | 12.6 | 2 / 0 |
| out_of_taxonomy | 0 | — | — | — | — | 1 | 1 / 0 | 1.00 | 1.0 | 0 / 0 |
| out_of_split | 22 | 22 / 0 | 1.00 | 18.5 | 3 / 0 | 30 | 30 / 0 | 1.00 | 24.8 | 9 / 0 |
| target_mismatch | 9 | 9 / 0 | 1.00 | 4.4 | 0 / 4 | 10 | 10 / 0 | 1.00 | 5.4 | 1 / 4 |
| unsupported_claim | 3 | 2 / 1 | 0.67 | 2.2 | 0 / 0 | 1 | 0 / 1 | 0.00 | 0.6 | 0 / 0 |
| **Union of the 4 core flags**¹ | **49** | **48 / 1** | **0.98** | 38.8 | 5 / 6 | **60** | **59 / 1** | **0.98** | 48.5 | 11 / 8 |

¹ Core flags: `probe_on_rank1_object`, `name_confusion`, `out_of_split`, `target_mismatch`. Each also flags cases the other three don't (A7-nomask: 9, 7, 9, 8 cases flagged by that rule alone).

### By category (wrong / right among flagged; A7-nomask)

| Flag | admission (12/13 wrong) | infra (3/9) | performance (16/17) | runtime (16/32) | scheduling (16/37) | service (19/21) | startup (4/21) |
|---|---|---|---|---|---|---|---|
| probe_on_rank1_object | 6 / 0 | — | 4 / 0 | 1 / 0 | — | 9 / 1 | — |
| name_confusion | — | — | 10 / 0 | 2 / 0 | — | 1 / 0 | — |
| out_of_split | 2 / 0 | — | 6 / 0 | 4 / 0 | — | 10 / 0 | — |
| target_mismatch | 1 / 0 | — | — | — | 8 / 0 | — | — |
| unsupported_claim | — | 0 / 1 | 2 / 0 | — | — | — | — |

A7-B1 is similar: per-category tables are in `runs/verifier_offline/A7-B1.json`.

## Reading

1. **High precision is partly a base-rate effect.** [Certain] Most flags fire in admission, performance and service, where the agent is already wrong 90–100% of the time. Read against category base rates, `probe_on_rank1_object` (20 wrong vs 18.9 expected) and `name_confusion` (13 vs 11.3) add little. The verifier doesn't know the category at run time, so they're still valid filters. But they don't pick out errors the category wouldn't predict anyway.
2. **`target_mismatch` is the cleanest signal.** [Certain] 9 wrong vs 4.4 expected, mostly scheduling, where the base error rate is only 43%. The agent puts `node/<x>` on scheduling causes the contract tags as APP (`node_cordon_mismatch`, `node_selector_mismatch`, `taint_toleration_mismatch`, `cpu_capacity_mismatch`). In 4 of 9 the fault type is already right. [Likely] A Submit-time check ("this cause requires an app object") converts some of those 4. Ceiling: about +4 cases.
3. **`out_of_split` (B5) is common and fixable but has little headroom.** [Certain] 22–30 rank-1 answers are `code_*` causes that can't occur in dev150. All are wrong. Only 3 (A7-nomask) to 9 (A7-B1) have the right object, so even a perfect fault-type re-pick caps the gain at about 3–9 cases. Caveat: excluding `code_*` uses split-level knowledge. It's documented in the build plan, not per-case labels, but the doc should say so if it's used.
4. **Rule 1 as written (wrong port vs a spec seen earlier) almost never fires** (0 and 6 cases). [Certain] The agent seldom reads the Service spec before probing: 61 of 69 failed probes over both runs had no prior spec, and 51 of those 61 used port 8080. The real B2 pattern is "probe blind on a guessed port". The harness returns "Connection failed" for any port without a recorded result (`snapshot.py`, `CheckServiceConnectivity`), so a blind failure carries no information. As a filter, `probe_on_rank1_object` is 20/21 and 27/27 wrong. But among the flagged wrong cases, only 1–2 have the object right. The probe *led* the agent to the wrong service, so a repair has to redirect the whole investigation. [Guessing] Conversion would be small.
5. **`name_confusion` (B6) costs steps, not answers.** [Likely] It's mostly in performance, where the agent is wrong for other reasons (B1 anchoring). The resolver can name the real pod from an earlier listing in only 4 of 13 (A7-nomask) and 5 of 15 (A7-B1) hits. [Certain] In the rest, the agent asked for a pod before ever listing pods, so a live resolver needs its own `GetResources pods` lookup. Expect fewer wasted steps and a little ECR, not JRA.
6. **Rule 4 found almost nothing: a real negative result.** [Certain] Per run it checked 128–130 quotes, 103–120 K8s reason tokens, 17–23 port mentions and about 170 tool-family citations in 150 summaries. Only 1–3 cases had any unsupported item, all the word "logs" with no log tool called, and those cases are not more often wrong. [Likely] Gemma 4 E4B's summaries quote what it saw faithfully. Its errors are in inference ("failed probe ⇒ this service is the fault"), and surface-level support checks can't catch that.
7. **In-sample caveat.** B2, B5 and B6 were coded by hand from dev50 transcripts, and dev150 contains all 50 dev50 cases. [Certain] Some of this precision is the rules being fitted to failures already seen. [Likely] Phase 5's test150 is the clean check.

## What is worth a live (GPU) ablation

Gate 2 (A7) needs +12 JRA cases on dev150 (McNemar p < 0.10). The union's realistic headroom (wrong cases that are already half right) is 11 on A7-nomask. So [Likely] **no verifier configuration passes Gate 2 on JRA alone.** It should be run once, reported honestly, and its main value moved to Phase 4.

| Candidate | Live form | Expected effect | Run? |
|---|---|---|---|
| Taxonomy + target kind (rule 3) | At Submit, reject a `code_*` cause or an object kind that breaks the cause's target tag, and re-ask once with the reason | +3 to +8 cases [Guessing]; no extra tool calls | **Yes, first.** Cheapest, deterministic, and the only rule with signal beyond category base rates |
| Probe annotation (rule 1) | Append to a failed probe on an unverified port: "port N not checked against the Service spec; Connection failed is the default for unknown ports" | Small JRA [Guessing]; may cut B2 anchoring in service/admission | Yes, combined with rule 3 in the same run, so it costs one run, not two |
| Name resolver (rule 2) | Rewrite a bare service name to the listed pod name before the tool call (needs a pod listing first in about 2 of 3 hits) | Fewer steps; JRA ≈ 0 | Optional; fold into the same run since it's harmless |
| Unsupported claims (rule 4) | — | None measurable | **No** |
| Union as abstention signal | Abstain when any core flag fires | A7-nomask: coverage 0.67, error on answered 0.38 vs 0.57 at full coverage. A7-B1: 0.60 / 0.39 vs 0.63 | No GPU needed. Carry into Phase 4 (Gate 4 / AURC) |

Suggested single live run: **A7-nomask + verifier (rules 1–3 live)** on dev150, paired against A7-nomask (or A7-final once it exists). Pre-register the `code_*` exclusion before it runs, since it uses split knowledge.
