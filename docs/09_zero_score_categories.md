# Why admission and performance score 0 (A7-B1, dev150)

Diagnostic only, so no gate depends on it. Source: `runs/A7-B1` traces, golden trajectories for train_pool_a7, alert files.
Rule: nothing here may be turned into a dev150-tuned prompt hint. Any fix is a component judged by Gate 2, and test150 stays untouched.

## Admission (13 cases, JRA 0)

| Ground truth | n | What the agent did |
|---|---|---|
| `namespace/boutique` + `namespace_*_quota_exceeded` (cpu, memory, pod, storage, service) | 9 | Named an app as the faulty object in every case. Never named the namespace. |
| `app/*` + `missing_service_account` | 3 | 1 right component (wrong fault), 2 wrong, 1 "no fault found" |
| other | 1 | wrong |

**Mechanism [Certain]:** the evidence for an admission fault lives in ReplicaSet events (`FailedCreate: exceeded quota` or `serviceaccount not found`) and in the ResourceQuota object.
- In all 150 dev150 cases (1,286 steps), the agent queried `replicaset` **0 times** and `resourcequota` **once**.
- It sees "No matching pods found" (boutique/admission/12, step 8). It then explains the missing pods as a Service selector problem instead of asking why the pods were never created.

**Training data covers it [Certain]:** train_pool_a7 has 32 admission cases. 60 of their 64 golden paths query `replicaset` and 40 query `resourcequota`.

## Performance (17 cases, JRA 0)

| Ground truth | n | Agent's fault type |
|---|---|---|
| `pod_network_delay` | 14 | never predicted: guessed `code_busy_loop`, `pod_cpu_overload`, `code_artificial_delay`, `container_memory_limit_too_low` |
| `pod_cpu_overload` | 3 | predicted `container_memory_limit_too_low` or `code_busy_loop` |

- Component accuracy: right in 6 of 17. That is 5 of 6 boutique cases, but only 1 of 11 train-ticket cases.
- **Mechanism 1, wrong fault type [Certain]:** FA = 0 in all 17. `pod_network_delay` never appears in a prediction, even when the alert says `LATENCY_DEGRADATION`.
- **Mechanism 2, red-herring alert [Certain for the example, Likely in general]:** GetAlerts was called in all 17 cases, and the true object is named in the alert every time. But train-ticket alerts list several services.
  - In trainticket/performance/7, ts-payment-service has a +29,389% p50 latency jump (the root). ts-inside-payment-service, which calls it, shows inherited latency. ts-order-service shows only a CPU-throttling line.
  - The agent picked ts-order-service, the CPU-saturation line, and called it `code_busy_loop`.
  - ts-order-service is the prediction in 6 of 11 train-ticket performance cases.
- **Training data covers it [Certain]:** 30 of the 41 train_pool_a7 performance cases are `pod_network_delay`. The golden path for perf/7 is only pods, services, endpoints, then GetAlerts and Submit.

## What this means for the plan

1. **SFT is aimed directly at the 30 zero cases.** Both missing skills (check ReplicaSet/ResourceQuota; latency alert → `pod_network_delay` on the most downstream degraded service) are taught by the golden trajectories. [Likely] Gate 2's +12 cases is reachable mostly from these two categories.
2. **The unseen-pair metric matters here:** most quota-exceeded dev150 cases share their exact pair with training. A gain there could be recall, not reasoning. Report admission gains separately.
3. **Not chosen:** adding "check ReplicaSet events" or "prefer the slowest downstream service" to the prompt. That hint is written from dev150 failures, so its dev150 score would be biased upward. If it is ever tested, the hint must come from train_pool analysis and be scored once on test150 at the end.
