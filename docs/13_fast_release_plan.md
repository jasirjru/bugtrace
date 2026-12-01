# Fast release plan: v1 in about 1 week (proposed 1 Dec 2026, 21:00 IST)

**Owner goal:** release as fast as possible. **Decision:** fine-tuning (Phase 3, Kaggle-dependent) moves to **v2**. v1 ships the measured agent, the verifier as an "I'm not sure" signal, safety tests, a one-time final exam, and the product shell.

| Day | Work | GPU time | Done when |
|---|---|---|---|
| 1 | Lock the deployed config (A7-F2 result). Merge `phase2-verifier` and `phase6-api-shell` (owner OK). Compute the verifier-based abstention offline on A7-F2 traces: risk–coverage curve, no GPU | — | Baseline number frozen; abstention curve in a doc |
| 2 | One live run: F2 plus the two cheap verifier rules (taxonomy, target kind), pre-registered as an amendment. Security pytest suite (prompt injection in logs, oversized output, path traversal, loop cap) | ~85 min | Gate-style comparison vs F2; security tests green |
| 3 | **Final exam:** freeze code, tag the commit, run test150 **once** with the final config and with the A7-B1 config, for the "before vs after" row | ~3 h | RESULTS table with CIs and McNemar |
| 4 | RESULTS.md, README (results first, one-command reproduce), LESSONS.md (Nemotron, fence bug, 69-min stall, masking finding, Kaggle queue) | — | A senior engineer can verify every claim in 15 min |
| 5 | Viewer polish, 3-minute demo video (owner records), publish the repo to GitHub (owner OK) | — | Public link |

**v2 (after release):** Kaggle SFT when GPU capacity allows (`docs/proposed_A8.md`, no-mask data ready), then Phase 4 robustness extras.

**Cut from v1:** fine-tuning, the learned triage prior, the degradation suite beyond the security tests, Docker verification (Docker isn't installed; it's documented as "untested" rather than faked).
