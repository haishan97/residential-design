"""QA scratch: check DOM id contract between app.js and index.html (not a deliverable)."""
import re
from pathlib import Path

web = Path("src/residential_design/web")
index = (web / "index.html").read_text(encoding="utf-8")
appjs = (web / "app.js").read_text(encoding="utf-8")
wb = (web / "workbench.js").read_text(encoding="utf-8")
ids = set(re.findall(r'\bid="([^"]+)"', index))
refs = set(re.findall(r'getElementById\(\s*["\']([^"\']+)["\']', appjs))
refs |= set(re.findall(r'querySelector(?:All)?\(\s*["\']#([A-Za-z0-9_-]+)', appjs))
refs |= set(re.findall(r'\$\$?\(\s*["\']#([A-Za-z0-9_-]+)', appjs))
missing = sorted(r for r in refs if r not in ids)
print("index ids:", len(ids), "app.js id refs:", len(refs))
print("app.js refs missing in index.html:", missing)
unused = sorted(i for i in ids if i not in refs and i not in appjs and i not in wb)
print("ids not referenced in js (informational):", unused)
print("app.js imports:", re.findall(r'^\s*import .*$', appjs, re.M)[:20])
print("workbench refs:", sorted(set(re.findall(r'getElementById\(\s*["\']([^"\']+)["\']', wb))))
print("workbench $ refs:", sorted(set(re.findall(r'\$\$?\(\s*["\']#([A-Za-z0-9_-]+)', wb))))
print("workbench document.querySelector refs:", sorted(set(re.findall(r'document\.querySelector(?:All)?\(\s*["\']#?([A-Za-z0-9_.\[\]="\'-]+)', wb)))[:20])
for m in re.finditer(r'<script[^>]*>', index):
    print("script tag:", m.group(0))
print("importmap:", re.findall(r'<script type="importmap">.*?</script>', index, re.S)[:1])
for name in ["styles.css", "app.js", "workbench.js", "plugins.html", "index.html", "vendor/three.module.js", "vendor/OrbitControls.js", "vendor/three.core.min.js", "vendor/lucide.min.js", "manifest.webmanifest", "sw.js"]:
    p = web / name
    print(f"{name:35} exists={p.exists()} size={p.stat().st_size if p.exists() else 0}")
