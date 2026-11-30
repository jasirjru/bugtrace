"""A6 audit: is llama-server's prompt cache the source of temperature-0 nondeterminism?

Sends the same step-1 prompt (a case that diverged between P1 runs) after different
"previous" prompts, first with cache_prompt on (the default used in every run), then off.
If outputs vary only with the cache on, the cache is the cause.
Needs the Gemma server on :8080 and nothing else using it.
Run: python -I scripts/test_prompt_cache.py
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8080/v1/chat/completions"
TARGET = "5c2e5cc33b2c"  # step-1 output differed between P1 and P1-nomask with an identical prompt
PREVIOUS = ["05b09a6eb71a", "c8db24593a1d", "9295cf3ccd3f", "9f37a4cd7652", "548873959ce7"]
MAX_TOKENS = 120
OUT = ROOT / "runs" / "audit_prompt_cache.json"


def step1_prompt(opaque_id: str) -> str:
    path = next((ROOT / "runs" / "P1" / "traces").glob(f"*/{opaque_id}/{opaque_id}.json"))
    return json.loads(path.read_text(encoding="utf-8"))["steps"][0]["prompt"]


def complete(prompt: str, cache: bool, max_tokens: int = MAX_TOKENS) -> str:
    body = {"model": "gemma-4-e4b", "messages": [{"role": "user", "content": prompt}], "temperature": 0,
            "max_tokens": max_tokens, "cache_prompt": cache,
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(URL, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"] or ""


def trial(cache: bool) -> list[str]:
    target = step1_prompt(TARGET)
    outputs = []
    for prev in PREVIOUS:
        complete(step1_prompt(prev), cache=cache, max_tokens=1)  # changes what the cache holds
        outputs.append(complete(target, cache=cache))
    return outputs


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    result = {}
    for cache in (True, False):
        outs = trial(cache)
        result[f"cache_{'on' if cache else 'off'}"] = {"distinct_outputs": len(set(outs)), "outputs": outs}
        print(f"cache_prompt={cache}: {len(set(outs))} distinct outputs over {len(outs)} identical requests")
        for o in sorted(set(outs)):
            print(f"   x{outs.count(o)}  {o[:110]!r}")
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
