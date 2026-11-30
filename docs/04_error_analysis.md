# Error analysis — spike runs R1–R3 (dev50)

**Method:**
1. First-pass automatic coding of every case (`scripts/code_failures.py`; the codes are listed in the script).
2. Hand reading of 21 transcripts step by step: 12 from R3 (Gemma 4 E4B) and 9 from R1 (Qwen3.5-4B). These cover all wrong answers, unfinished cases and loop cases in those samples.
3. Raw-output reading of 9 more failing steps: 7 from R2 and 2 from R1.
4. The 2 pipeline-check traces.

Hand-coded counts below are **out of the transcripts read**, not the whole run.

## A. Harness failures — fixable with plain code

| Code | What happens | R1 Qwen | R2 Qwen (free) | R3 Gemma | Evidence |
|---|---|---|---|---|---|
| A1 Context exhaustion | History grows past 16K tokens. Later steps fail or are cut off, so the case never submits | 12/50 | 6/50 | 9/50 | `trainticket/runtime/33` (R3): full evidence (ECR = 1) by step 7. One large `GetErrorLogs` output took the prompt to 19.2K tokens, and 13 steps then failed |
| A1a …lost after the evidence was already complete | Unsubmitted, but ECR = 1 | 2 | 0 | 3 | Same as above |
| A2 Identical-call loops (≥3 repeats) | Same tool with the same arguments, over and over | 17/50 | 16/50 | **1/50** | R1 `admission/40`: `CheckServiceConnectivity adservice:6379` 16 times in a row |
| A3 Unparseable output | JSON in single quotes, or output cut off at the end of the context | 12/50 | **36/50** | 9/50 | R2: "Expecting property name enclosed in double quotes". The grammar removes these; R1's remaining ones are outputs cut off at the end of the context |
| A4 Missing or invalid tool arguments | The tool call has an empty `{}` or a disallowed value | 17/50 | 0/50 | 0/50 auto-coded (validation errors that come back as observation text are not counted; seen in 1 read case) | R1 `GetServiceDependencies {}`; R3 `CheckNodeServiceStatus service_name="node_network_packet_loss"` |

**TrainTicket is where A1 bites.** It accounts for 8 of R1's 20 and 7 of R3's 10 unsubmitted cases. Its pod lists and error logs are much larger.

## B. Reasoning failures — need priors, rules or knowledge

| Code | What happens | Count in transcripts read | Examples |
|---|---|---|---|
| B1 Anchors on the first visible symptom | Blames the alerted or failing hop instead of tracing upstream | 5 of 12 (R3) | `trainticket/performance/7`: picked the CPU-throttled `ts-order-service`; the truth was network delay on `ts-payment-service` |
| B2 Trusts an invalid probe | Probes the wrong port (often 8080), gets "Connection failed", and treats that as evidence | 4 of 12 (R3), 3 of 9 (R1) | `admission/31`: the Service exposes 9555, the probe used 8080 |
| B3 Never checks namespace-level objects | No ResourceQuota or ReplicaSet events inspected | **every admission case read; admission 0/4 in all three runs** | `admission/40`: concluded selector mismatch; the truth was a pod quota |
| B4 Right component, near-miss fault type | readiness vs liveness probe; PV binding vs PVC storage class; missing service account vs zero replicas | 3 of 12 (R3) | `runtime/41`, `scheduling/140`, `admission/3` |
| B5 Invents a code defect | After reading source code, predicts a code-defect fault type that doesn't exist in this split | 2 of 12 (R3) | `service/32`, `service/54` → `code_artificial_delay` |
| B6 Pod-name vs service-name confusion | `DescribeResource pod ts-preserve-service` returns NotFound, wasting steps | 2 of 12 (R3) | `trainticket/runtime/47` |

## C. What the models already do well

- **Startup faults:** 6/8 in R1 and 5/5 boutique startup in R3. The pod list plus one `DescribeResource` gives the answer in 2–3 steps.
- **Gemma rarely loops** (RAR 0.015) and submits 80% of the time.

## What this means for the design

1. **A1–A4 are cheap, deterministic fixes,** each a clean ablation:
   - an observation budget plus history compaction;
   - a forced submit near the context or step limit;
   - a duplicate-call guard;
   - per-tool JSON-schema grammar, so required arguments are enforced.

   Upper bound if A1 were fixed: [Guessing] R3 would gain at most 3 JRA cases, the A1a cases, taking it from 0.40 to about 0.46.
2. **B2 is a verifier rule with a measurable effect:** a connectivity result counts as evidence only if the port matches a port in the Service spec. This is the "evidence verification" component the briefs asked for, now grounded in observed failures.
3. **B3 and B1 are where a triage prior can earn its place.** Cheap features from the first `GetResources` and the alerts can steer the agent toward namespace-level objects. For example: all pods Running, but a deployment has no pods for its selector. Note this prior comes from Kubernetes rules, not from metrics. That matches the audit finding that only 22.5% of cases have metrics.
4. **B5 argues for constraining the fault-type vocabulary in the Submit schema** to the benchmark's published taxonomy, scored against the split in use.
