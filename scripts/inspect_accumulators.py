"""Inspect accumulator-like nodes to see exact entry field shapes."""
from __future__ import annotations

import json

with open("agent_1.json", encoding="utf-8") as f:
    data = json.load(f)

targets = [
    "Acomulador 2",
    "Acomulador Atrasado",
    "Agendado",
    "Listas_informes",
    "Listas_informes 1",
    "Distincion x agents",
    "Distincion x agents1",
]
for node in data["nodes"]:
    if node["name"] in targets:
        print(f"\n=== {node['name']} ({node['type']}) ===")
        js = node["parameters"].get("jsCode", "")
        print(js[:3000])
        if len(js) > 3000:  # noqa: PLR2004 — display cap for inspection
            print("...[truncated]...")
