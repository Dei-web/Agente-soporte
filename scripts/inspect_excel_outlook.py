"""Extract Excel + Notificar_retraso nodes from agent_1.json."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
data = json.loads((ROOT / "agent_1.json").read_text(encoding="utf-8"))

targets = (
    "Excel",
    "Excel2",
    "Notificar_retraso",
    "Notificar_retraso2",
    "Edit Fields",
    "Edit Fields1",
    "Build_pivot",
    "Build_pivot2",
    "Code in JavaScript",
    "Code in JavaScript1",
    "Code in JavaScript2",
)

for node in data["nodes"]:
    name = node.get("name", "")
    ntype = node.get("type", "")
    if (
        name in targets
        or "Outlook" in ntype
        or "spreadsheet" in ntype.lower()
        or "convertToFile" in ntype
    ):
        print("=" * 80)
        print(f"NAME: {name}  TYPE: {ntype}")
        print("-" * 80)
        params = node.get("parameters", {})
        print(json.dumps(params, indent=2, ensure_ascii=False)[:5000])
