"""Dump every Code/Set node related to Armar_excel & flatten loops."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
data = json.loads((ROOT / "agent_1.json").read_text(encoding="utf-8"))

names_of_interest = (
    "Armar_excel",
    "Armar_excel1",
    "Build_pivot",
    "Build_pivot2",
    "Code in JavaScript",
    "Code in JavaScript1",
    "Code in JavaScript2",
    "Code in JavaScript3",
    "Code in JavaScript4",
    "Code in JavaScript5",
    "Map per agente",
    "Flatten",
    "Aplanar",
    "Agrupar",
)

for node in data["nodes"]:
    name = node.get("name", "")
    if any(t in name for t in ("Armar", "Flatten", "Aplanar", "Agrupar", "Map", "Build")) or name in names_of_interest:  # noqa: E501
        print("=" * 90)
        print(f"NAME: {name}  TYPE: {node.get('type')}")
        params = node.get("parameters", {})
        # print js code unrolled
        if "jsCode" in params:
            print(params["jsCode"])
        else:
            print(json.dumps(params, indent=2, ensure_ascii=False)[:3500])
