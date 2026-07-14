"""Inspect Agendado accumulator and conv accumulator."""
from __future__ import annotations

import json

with open("agent_1.json", encoding="utf-8") as f:
    data = json.load(f)

for node in data["nodes"]:
    if node["name"] in ("Agendado", "Acomulador Atrasado"):
        print(f"\n=== {node['name']} ===")
        print(node["parameters"].get("jsCode", "")[:3500])
