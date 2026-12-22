# i18n fragment conventions (HCI work packages)

Runtime: `src/residential_design/web/i18n/index.js` (already implemented). Import it from
page modules as `import { t, initI18n, onLocaleChange, getLocale, formatNumber } from "/assets/i18n/index.js";`.
Never import `zh-CN.js` / `en-US.js` directly from application code.

## Dictionary fragments

Each work package owns exactly one surface name and writes two JSON files:

```
tools/i18n/parts/zh-CN.<surface>.json
tools/i18n/parts/en-US.<surface>.json
```

Both are flat objects `{ "key": "value" }` with **identical key sets**. Values are strings.
The lead merges them with `scripts/build_i18n_dicts.py` into `web/i18n/zh-CN.js` and `en-US.js`.
Do not edit the generated dictionaries or another package's fragments.

| Surface | Owner file(s) | Key shape |
| --- | --- | --- |
| `core` | lead (i18n runtime) | `app.title`, `app.pageTitle`, `app.description`, `settings.language` (do not redefine) |
| `shell` | `web/index.html` static markup | `app.*`, `nav.*`, `chat.*`, `settings.*`, `cad.*`, `render.*`, `workbench.*`, `rules.*`, `a11y.*` |
| `app` | `web/app.js` dynamic strings | `<namespace>.app.<name>` |
| `wb` | `web/workbench.js` dynamic strings | `<namespace>.wb.<name>` |
| `plg` | `web/plugins.html` static + inline script | `<namespace>.plg.<name>` |
| `rem` | `web/remote-assets.html` static + inline script | `<namespace>.rem.<name>` |

Allowed namespaces: `app`, `nav`, `project`, `chat`, `rules`, `cad`, `workbench`, `render`,
`settings`, `plugins`, `assets`, `sources`, `errors`, `a11y`, `units`, `time`.
Keys are lowerCamelCase segments: `chat.app.toast.sent`, `rules.app.status.pass`.
Every package except `shell` must include its surface segment as the second segment so keys
never collide across packages.

## Value rules

- Chinese value = natural Simplified Chinese UI copy (same meaning as before, may polish lightly).
- English value = concise, idiomatic UI English; no CJK characters at all. Keep brand names
  (`Residential Design`, `Blender`, `Cycles`, `EEVEE Next`, `CAD`, `Scene IR`, `WebGL`), units
  (`mm`, `m²`, `kW`, `°C`), file names, API fields and product SKUs verbatim.
- Interpolation uses named placeholders: `"已提交「{name}」"` / `"Submitted \"{name}\""`.
  Call `t("chat.app.submitted", { name })`. Never build sentences by concatenating fragments.
- Plurals: when a message depends on `count`, provide the base key plus `__one` and `__other`
  in BOTH locales (Chinese repeats the same text in both variants) and call `t(key, { count })`.
  Example: `"rules.app.pending"`, `"rules.app.pending__one"`, `"rules.app.pending__other"`.
  Use it where English needs singular/plural (`1 item` vs `2 items`). Do not bother for units
  like `3 m²` or for languages where the noun does not change.
- Numbers shown to users go through `formatNumber(value)` where it improves readability
  (counts, scores); technical coordinates may keep raw values.
- `Intl` is available in all supported browsers; never add a dependency.

## What is translated vs. not

Translate: labels, headings, buttons, placeholders, titles, aria-labels, tooltips, toasts,
status text, empty/loading/error states, static option labels, rule titles, severity labels,
confirm()/alert() copy, document titles, locally generated messages.

Do not translate: user input, project names, catalog/product names coming from the backend,
file names and paths, API field names, model IDs, raw backend `detail`/`message` text
(show it verbatim), log-only strings that never reach the UI, CSS class names, test tokens.

## Runtime behaviour

- Call `initI18n()` once per page before rendering dynamic content.
- Dynamic regions must re-render on language change:
  `onLocaleChange(() => { /* re-render functions that read t() */ })` or listen for the
  `rd:locale-change` DOM event. Never reload the page and never drop project/chat/view state.
- `t()` reads the current locale at call time; strings computed once at module load must be
  recomputed on locale change (use functions instead of frozen constants for visible labels).

## Verification before handing back

- `node --check` the edited module (copy to a `.mjs` temp file if needed) — syntax must pass.
- Every `t("literal.key")` in your code exists in both of your JSON files, and every fragment
  key is used (no orphans).
- JSON is UTF-8, no trailing commas, both locales have the same keys.
- Do not run git commit/push. Do not edit files outside your assigned scope.
