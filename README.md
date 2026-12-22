# Residential Design

**English** | [简体中文](README.zh-CN.md)

Natural-language residential design workbench. One brief becomes a reviewable floor plan, an interactive 3D home, and a path-traced render.

![Cycles path-traced living room](docs/showcase/assets/03_cycles_final_living.png)

<sub>Computer-generated image (Blender 5.2, Cycles GPU, 1600×1024). Not a photograph.</sub>

## Highlights

- **Three inputs.** Text brief, floor-plan image, or product model / category.
- **One scene graph.** CAD drawings, WebGL preview and native Blender renders consume the same Scene IR.
- **Deterministic core.** Rule checks, input guardrails, layout compilation and continuously autosaved plans in Python.
- **Optional AI adapters.** External semantic agent for intent extraction; pluggable vision and search connectors.
- **Native rendering.** EEVEE Next for fast previews; Cycles GPU path tracing for final frames.
- **Asset pipeline.** CC0 furniture and PBR floors, license-gated real-product import, automated clipping audit.
- **Bilingual glass UI.** zh-CN / en-US switching across the workbench, plugins and remote assets; frosted-glass design system with unified radius tokens; projects behave as living plans with autosave and timestamped snapshots.
- **Procedural furniture.** Optional DeepSeek vision to whitelisted parametric spec to local Blender GLB and preview, stored in the runtime library and rendered by both WebGL and native Blender (clearly labelled approximations).
- **Cloud 3DGS gateway.** Self-hosted provider adapter with encrypted staging, signed downloads and vendor templates for future photogrammetry services.
- **Local first.** Offline demo with the mock adapter. No API key required.

## Architecture

![Architecture](docs/showcase/assets/architecture.en.png)

| Layer | Responsibility | Key modules |
| --- | --- | --- |
| Input | Text brief, floor-plan image, product model | `agents.py`, `vision.py`, `plugins/` |
| Deterministic engine | Clarification, defaults, rule checks, layout and geometry compilation, versioning | `rules.py`, `guard.py`, `preview.py`, `store.py` |
| CAD workbench | Plan and MEP views, layers, measurement, DXF / PDF, A3 sheets | `web/app.js`, `cad.py` |
| WebGL workbench | Interactive 3D, PBR floors, contact shadows, glTF furniture | `web/workbench.js` |
| Blender worker | EEVEE Next and Cycles GPU rendering, glTF placement | `blender_worker.py` |
| Asset pipeline | Model library, flooring library, real-product import and render gate | `web/assets/`, `import_real_asset.py`, `real-products-gate.js` |
| Sourcing | Product snapshots, search connectors, modeling requests | `sourcing.py`, `plugins/builtin/brand_sourcing.py` |
| Quality | Clipping audit, test suite, smoke checks, release build | `audit_clipping.py`, `tests/`, `build_release.py` |

## Quick Start

### Windows

1. Install Python 3.11.
2. Double-click `start.bat`.
3. Open <http://127.0.0.1:8000/>.

The launcher uses the external semantic agent when `.env` provides `DESIGN_SEMANTIC_AGENT_API_KEY`; otherwise it falls back to the offline deterministic mock adapter.

External semantic agent: copy `.env.example` to `.env`, fill `DESIGN_SEMANTIC_AGENT_*`, then double-click `start.bat` or run:

```powershell
.\scripts\start.ps1
```

### Manual

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,cad]"
$env:DESIGN_AGENT_MODE = "mock"
.\.venv\Scripts\python.exe -m uvicorn residential_design.api:app --app-dir src --host 127.0.0.1 --port 8000
```

### Docker

```powershell
docker compose up --build
```

## Renders

| Cycles GPU · living room | Cycles GPU · dining |
| --- | --- |
| ![Living room](docs/showcase/assets/03_cycles_final_living.png) | ![Dining](docs/showcase/assets/04_cycles_final_dining.png) |

| Cycles GPU · bedroom | Cycles GPU · overview |
| --- | --- |
| ![Bedroom](docs/showcase/assets/05_cycles_final_bedroom.png) | ![Overview](docs/showcase/assets/06_cycles_final_overview.png) |

![Plugin workbench](docs/showcase/assets/02_plugins.png)

## Key Code

Full walkthrough with line references: [docs/showcase/key-code.md](docs/showcase/key-code.md).

| Area | Entry point |
| --- | --- |
| Real-product render gate | `web/real-products-gate.js` · `isRealProductEligible` |
| Workbench model binding | `web/workbench.js` · `loadRealProductBindings`, `resolveModelBinding` |
| Import and authorization checks | `scripts/import_real_asset.py` · `_render_gate`, `_normalize_meta` |
| Blender glTF placement | `blender_worker.py` · `_place_gltf`, `try_add_gltf_vignette` |
| Cycles configuration | `blender_worker.py` · `configure_cycles` |
| Sourcing | `sourcing.py` · `search_candidates`, `ModelingRequestStore` |
| Clipping audit | `scripts/audit_clipping.py` · `audit_preview` |
| Scene compilation | `preview.py` · `build_preview` |

```js
// src/residential_design/web/real-products-gate.js
export function isRealProductEligible(entry, today) {
  if (!entry || typeof entry !== "object") return false;
  const day = typeof today === "string" && today ? today : new Date().toISOString().slice(0, 10);
  const expires = expiresAt(entry);
  const gate = entry.render_gate;
  if (!gate || gate.eligible !== true) return false;
  if (entry.status !== "approved" || entry.review_status !== "approved") return false;
  if (entry.authorization_status === "revoked" || entry.revocation != null) return false;
  if (expires != null && String(expires) < day) return false;
  const url = entry.web_url;
  if (typeof url !== "string" || !url.startsWith(REAL_PRODUCT_PREFIX)) return false;
  if (url.includes("..")) return false;
  return true;
}
```

## Project Layout

```text
residential-design/
├── start.bat                     Windows launcher (offline demo)
├── src/residential_design/
│   ├── api.py                    FastAPI application · 74 routes
│   ├── agents.py · vision.py     Semantic and vision adapters
│   ├── rules.py · guard.py       Rule checks and input guardrails
│   ├── preview.py                Scene IR compiler
│   ├── blender.py · blender_worker.py
│   ├── sourcing.py · plugins/    Product sourcing and plugins
│   ├── web/                      Workbench, PWA, vendored three.js, CC0 assets
│   └── data/                     Asset, flooring, brand and product manifests
├── scripts/                      Import, audit, release, smoke, benchmarks
├── tests/                        pytest suite
├── docs/                         Architecture, QA, guides, compliance
├── platforms/                    Desktop and mobile shells
└── LICENSE · NOTICE · THIRD_PARTY_NOTICES.md · CITATION.cff
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\public_release_audit.py
```

- 609 pytest cases pass.
- GitHub Actions runs lint, public-release audit and tests on every push and pull request.
- `scripts/public_release_audit.py` checks for secrets, runtime data, personal paths and unlicensed brand assets.

## Documentation

- [Key code walkthrough](docs/showcase/key-code.md)
- [Release notes v0.4.0](docs/product/release-notes-v0.4.0.md)
- [Acceptance report v0.4.0](docs/qa/acceptance-report-v0.4.0.md)
- [Realism plan and measurements](docs/rendering/realism-plan.md)
- [Asset library](docs/assets/README.md)
- [Real-product asset specification](docs/assets/real-product-asset-spec.md)
- [Public release compliance](docs/legal/public-release-compliance.md)
- [Git guide (Chinese)](docs/onboarding/git-beginner-guide.zh-CN.md)
- [Development manual](docs/development-manual.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Code of Conduct](CODE_OF_CONDUCT.md)

## Assets and Licenses

- Code and documentation: Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
- Third-party models, textures and libraries: MIT, ISC, CC0 or CC BY 4.0 as listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). CC BY assets require attribution and modification notes; keep the notices with any redistribution.
- Brand names and product data appear as factual references only. No affiliation, sponsorship or endorsement is implied.
- Real-product assets enter the library only after license and authorization checks and manual approval. Assets whose license does not allow redistribution stay out of this repository.
- Rendered images are computer-generated illustrations. Design output requires review by qualified professionals.

## Acknowledgements

- **Poly Haven** and the model and texture authors: Vibrant Nordic, Kuutti Siitonen, Amin, Patrik Pangerl, James Ray Cock, Dimitrios Savva, Jenelle van Heerden, Sergej Majboroda, Rob Tuytel, Amal Kumar.
- **three.js** contributors (MIT).
- **Lucide** icons (ISC).
- **Khronos Group**: glTF specification and sample assets.
- **Blender Foundation**: EEVEE Next and Cycles.
- **FastAPI**, **Starlette**, **Uvicorn**, **Pydantic**, **HTTPX**, **Pillow**, **Shapely**, **ReportLab**, **ezdxf**, **pytest**, **ruff**, **Hypothesis** and their maintainers.

## Citation

Use [CITATION.cff](CITATION.cff) or cite the repository URL.

## License

[Apache License 2.0](LICENSE) © Residential Design contributors.
