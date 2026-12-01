"""Tiny stand-in for Cloud-OpsBench's reference contracts (used by tests/test_api_confidence.py).

Only the lines the verifier parses are kept: List A (root causes + target kind) and List B (names).
"""

_APPS = {
    "boutique": ["redis-cart", "adservice", "cartservice"],
    "train-ticket": ["ts-order-service", "ts-auth-service"],
}


def build_expected_output(system: str = "train-ticket") -> str:
    apps = _APPS.get(system, _APPS["train-ticket"])
    return f"""
**[List A: Valid Root Causes]**
- image_registry_dns_failure (Requires Target: APP): registry host cannot be resolved
- network_delay (Requires Target: APP): added latency
- node_network_packet_loss (Requires Target: NODE): node packet loss
- namespace_memory_quota_exceeded (Requires Target: NAMESPACE): quota
- code_artificial_delay (Requires Target: APP): delay in code

**[List B: Valid Resource Names]**
- Nodes: ['master', 'worker-01']
- APP: {apps!r}
- Namespaces: ['boutique', 'train-ticket']
"""
