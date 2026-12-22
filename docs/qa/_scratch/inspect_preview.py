"""QA scratch inspector (not part of deliverables)."""
import json
import pathlib
import sys

import httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001"
pid = sys.argv[2] if len(sys.argv) > 2 else "prj_9f752736e5e24a74ac7bf25fb2e179e7"
out = pathlib.Path(__file__).resolve().parent.parent / "evidence"
out.mkdir(exist_ok=True)

r = httpx.get(f"{base}/v1/projects/{pid}/preview", timeout=30)
print(r.status_code, r.headers.get("content-type"), len(r.content))
d = r.json()
(out / "preview_baseline.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def shape(o, depth=0):
    pad = "  " * depth
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, (dict, list)):
                print(f"{pad}{k}: {type(v).__name__}[{len(v)}]")
                if depth < 2:
                    shape(v, depth + 1)
            else:
                print(f"{pad}{k}: {str(v)[:100]}")
    elif isinstance(o, list) and o:
        print(f"{pad}[0] sample:")
        shape(o[0], depth + 1)


shape(d)
