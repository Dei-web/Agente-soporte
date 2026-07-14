"""Inspect agent_1.json INSERT / Postgres nodes to understand routing."""
from __future__ import annotations

import json

with open("agent_1.json", encoding="utf-8") as f:
    data = json.load(f)

for node in data["nodes"]:
    params = node.get("parameters", {})
    name = node.get("name", "")
    ntype = node.get("type", "")
    blob = json.dumps(params, ensure_ascii=False).upper()
    if (
        "INSERT" in blob
        or "postgres" in ntype.lower()
        or "tickets_doc" in blob.lower()
    ):
        print(f"\n=== {name} ({ntype}) ===")
        print(json.dumps(params, indent=2, ensure_ascii=False)[:1500])

print("\n\n=== STATUS IFs / Switch ===")
for node in data["nodes"]:
    ntype = node.get("type", "")
    if "switch" in ntype.lower() or node.get("name", "").lower().startswith("if"):
        print(f"\n--- {node['name']} ({ntype}) ---")
        print(json.dumps(node.get("parameters", {}), indent=2, ensure_ascii=False)[:1200])
