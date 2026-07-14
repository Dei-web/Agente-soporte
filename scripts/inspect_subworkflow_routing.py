"""Inspect subworkflow sin-doc accumulator + score=0.5 routing."""
from __future__ import annotations

import json

with open("subworkflow.json", encoding="utf-8") as f:
    data = json.load(f)

for node in data["nodes"]:
    n = node["name"]
    if any(k in n.lower() for k in ("acomulador", "swich", "switch", "if", "code", "set_state")):
        params = node.get("parameters", {})
        print(f"\n=== {n} ({node['type']}) ===")
        if "jsCode" in params:
            print(params["jsCode"][:2000])
        elif "conditions" in params:
            print(json.dumps(params["conditions"], indent=2, ensure_ascii=False)[:1500])
        elif "rules" in params:
            print(json.dumps(params["rules"], indent=2, ensure_ascii=False)[:1500])
        else:
            print(json.dumps(params, indent=2, ensure_ascii=False)[:1500])
