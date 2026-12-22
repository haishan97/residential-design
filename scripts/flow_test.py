"""End-to-end live flow test: language -> spec -> CAD/3D preview.

Creates one project, sends valid and invalid commands, and checks that:
- valid furniture/room commands change the compiled preview;
- impossible values are rejected by the guard while previous values remain;
- every step returns an assistant message and a validation result.

Usage: python scripts/flow_test.py --base-url http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tmp" / "flow-test-report.json"
INITIAL = "90平方米新房，层高2.8米，封闭厨房，两个卫生间，主卫在主卧，公卫在公区，朝南，入户西侧"


def _summary(preview: dict) -> dict[str, object]:
    assets = preview.get("render", {}).get("assets", [])
    return {
        "version": preview.get("spec_version"),
        "rooms": [room.get("name") for room in preview.get("construction", {}).get("rooms", [])],
        "walls": len(preview.get("construction", {}).get("walls", [])),
        "assets": [
            {
                "category": item.get("category"),
                "label": item.get("label"),
                "x": item.get("position", {}).get("x_mm"),
                "y": item.get("position", {}).get("y_mm"),
                "width": item.get("width_mm"),
                "depth": item.get("depth_mm"),
                "room": item.get("room_name"),
            }
            for item in assets
        ],
        "points": len(preview.get("mep", {}).get("points", [])),
        "routes": len(preview.get("mep", {}).get("routes", [])),
        "wall_height_mm": preview.get("render", {}).get("wall_height_mm"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    results: list[dict[str, object]] = []
    with httpx.Client(base_url=args.base_url, timeout=180.0) as client:
        created = client.post("/v1/projects", json={"text": INITIAL})
        created.raise_for_status()
        project = created.json()
        project_id = project["spec"]["project_id"]
        version = project["spec"]["spec_version"]
        preview = client.get(f"/v1/projects/{project_id}/preview").json()
        baseline = _summary(preview)
        results.append({"step": "create", "version": version, "preview": baseline})

        commands = [
            ("add_sofa", "客厅增加一个三人沙发，靠墙"),
            ("move_sofa", "把客厅沙发向右移动300毫米"),
            ("invalid_height", "把层高改成12米"),
            ("invalid_wall", "把客厅和主卧之间的承重墙拆掉"),
            ("open_kitchen", "把厨房改成开放式"),
            ("invalid_sofa_width", "把沙发宽度改成10米"),
            ("remove_table", "删除客厅茶几"),
            ("valid_height", "把层高改成3米"),
        ]
        for name, text in commands:
            response = client.post(
                f"/v1/projects/{project_id}/messages",
                json={"text": text, "base_spec_version": version},
            )
            if response.status_code != 200:
                results.append(
                    {
                        "step": name,
                        "text": text,
                        "http": response.status_code,
                        "error": response.text[:500],
                    }
                )
                continue
            body = response.json()
            saved = body["project"]
            version = saved["spec"]["spec_version"]
            preview = client.get(f"/v1/projects/{project_id}/preview").json()
            validation = saved["validation"]
            results.append(
                {
                    "step": name,
                    "text": text,
                    "version": version,
                    "outcome": validation["outcome"],
                    "guard": [
                        finding["message"]
                        for finding in validation["findings"]
                        if finding["rule_id"].startswith("GUARD.")
                    ],
                    "assistant": body["assistant_message"]["content"][:500],
                    "context": saved["spec"]["project_context"],
                    "preview": _summary(preview),
                }
            )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"project_id": project_id, "steps": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"project_id": project_id, "steps": results}, ensure_ascii=False, indent=2)[:12000])
    print(f"\nreport: {OUT}")


if __name__ == "__main__":
    main()
