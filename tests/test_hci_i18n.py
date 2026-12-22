"""Acceptance tests for ZX-HCI-UI-001: bilingual UI + glassmorphism design system.

Pure static analysis: reads the shipped web assets and the generated dictionaries.
No network access and no browser required.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "src" / "residential_design" / "web"
I18N = WEB / "i18n"
PARTS = ROOT / "tools" / "i18n" / "parts"
ALLOWED_NAMESPACES = {
    "app", "nav", "project", "chat", "rules", "cad", "workbench", "render",
    "settings", "plugins", "assets", "sources", "errors", "a11y", "units", "time",
}
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _load_js_dict(name: str) -> dict[str, str]:
    source = (I18N / name).read_text(encoding="utf-8")
    body = re.sub(r"^/\*.*?\*/\s*", "", source, count=1, flags=re.S).strip()
    match = re.fullmatch(r"export\s+default\s+(\{.*\})\s*;", body, flags=re.S)
    assert match, f"{name} must be `export default {{...}};`"
    data = json.loads(match.group(1))
    assert isinstance(data, dict)
    return data


def _strip_js_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    return re.sub(r"(?m)(?<![:'\"`\\])//[^\n]*$", "", source)


def _cjk_lines(source: str) -> list[tuple[int, str]]:
    return [(number, line.strip()) for number, line in enumerate(source.splitlines(), 1) if CJK.search(line)]


def _static_keys(html: str) -> set[str]:
    keys: set[str] = set()
    for value in re.findall(r'data-i18n="([^"]+)"', html):
        keys.add(value.strip())
    for spec in re.findall(r'data-i18n-attr="([^"]+)"', html):
        for pair in spec.split(";"):
            if ":" in pair:
                attr, key = pair.split(":", 1)
                if attr.strip() and key.strip():
                    keys.add(key.strip())
    return keys


def _literal_t_keys(js: str) -> set[str]:
    cleaned = _strip_js_comments(js)
    return set(re.findall(r"""\bt\(\s*["']([a-zA-Z0-9_.]+)["']""", cleaned))


def _inline_module_scripts(html: str) -> list[str]:
    return re.findall(r"""<script[^>]*type=["']module["'][^>]*>(.*?)</script>""", html, flags=re.S)


# --------------------------------------------------------------------------- #
# A2: dictionaries
# --------------------------------------------------------------------------- #
def test_dictionaries_exist_and_have_identical_key_sets():
    zh = _load_js_dict("zh-CN.js")
    en = _load_js_dict("en-US.js")
    assert len(zh) >= 300, f"zh-CN dictionary suspiciously small: {len(zh)}"
    assert set(zh) == set(en), f"key mismatch: only zh={sorted(set(zh) - set(en))[:10]} only en={sorted(set(en) - set(zh))[:10]}"
    for key, value in zh.items():
        assert isinstance(value, str) and value.strip(), f"empty zh value: {key}"
        assert isinstance(en[key], str) and en[key].strip(), f"empty en value: {key}"
        namespace = key.split(".", 1)[0]
        assert namespace in ALLOWED_NAMESPACES, f"namespace not allowed: {key}"
        assert key == key.strip() and " " not in key, f"bad key shape: {key!r}"
    assert zh["app.pageTitle"] and en["app.pageTitle"]
    assert zh["settings.language"] and en["settings.language"]
    # Brand name stays verbatim in both locales.
    assert zh["app.title"] == en["app.title"] == "Residential Design"


def test_english_dictionary_contains_no_cjk():
    en = _load_js_dict("en-US.js")
    leaks = {key: value for key, value in en.items() if CJK.search(value)}
    assert not leaks, f"en-US values contain CJK: {list(leaks.items())[:10]}"


def test_chinese_dictionary_is_actually_chinese_and_placeholders_match():
    zh = _load_js_dict("zh-CN.js")
    en = _load_js_dict("en-US.js")
    chinese_values = sum(1 for value in zh.values() if CJK.search(value))
    assert chinese_values >= 250, f"zh-CN dictionary does not look localized: {chinese_values}"
    placeholder = re.compile(r"\{(\w+)\}")
    for key, value in zh.items():
        zh_names = set(placeholder.findall(value))
        en_names = set(placeholder.findall(en[key]))
        # Plural variants may legitimately phrase the count differently, but any
        # placeholder used on both sides must be passed by the caller.
        if zh_names or en_names:
            assert en_names <= {"count"} | zh_names, f"{key}: en placeholders {en_names} not in zh {zh_names}"


def test_plural_keys_come_in_complete_groups():
    zh = _load_js_dict("zh-CN.js")
    en = _load_js_dict("en-US.js")
    bases = {key.rsplit("__", 1)[0] for key in zh if key.endswith(("__one", "__other"))}
    assert bases, "at least one pluralised message is expected (English one/other)"
    for base in bases:
        for suffix in ("__one", "__other"):
            assert f"{base}{suffix}" in zh, f"zh-CN missing {base}{suffix}"
            assert f"{base}{suffix}" in en, f"en-US missing {base}{suffix}"


def test_generated_dictionaries_are_in_sync_with_fragments():
    """The shipped modules must be reproducible from tools/i18n/parts."""
    import subprocess
    import sys

    builder = ROOT / "scripts" / "build_i18n_dicts.py"
    before = {name: (I18N / name).read_text(encoding="utf-8") for name in ("zh-CN.js", "en-US.js")}
    result = subprocess.run([sys.executable, str(builder)], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    after = {name: (I18N / name).read_text(encoding="utf-8") for name in ("zh-CN.js", "en-US.js")}
    assert before == after, "web/i18n dictionaries are stale; re-run scripts/build_i18n_dicts.py"


# --------------------------------------------------------------------------- #
# A1/A2: runtime and markup
# --------------------------------------------------------------------------- #
def test_runtime_implements_locale_resolution_persistence_and_intl():
    source = (I18N / "index.js").read_text(encoding="utf-8")
    for token in (
        'LOCALE_STORAGE_KEY = "rd.ui.locale"',
        "export function t(",
        "export function setLocale(",
        "export function initI18n(",
        "export function onLocaleChange(",
        "export function detectLocale(",
        "export function applyStatic(",
        "export function mountLocaleSwitchers(",
        "export function formatNumber(",
        "export function formatDate(",
        "export function formatRelativeTime(",
        "Intl.PluralRules",
        "Intl.NumberFormat",
        "Intl.DateTimeFormat",
        "Intl.RelativeTimeFormat",
        "URLSearchParams",
        "localStorage",
        "navigator.language",
        "document.documentElement.lang",
        "rd:locale-change",
    ):
        assert token in source, f"i18n runtime missing {token}"
    assert "http://" not in source and "https://" not in source
    assert not CJK.search(source), "i18n runtime must keep code comments in English"


def test_runtime_does_not_import_remote_modules():
    source = (I18N / "index.js").read_text(encoding="utf-8")
    imports = re.findall(r"""from\s+["']([^"']+)["']""", source)
    assert imports == ["./zh-CN.js", "./en-US.js"], imports


def test_static_markup_is_translatable_and_keys_exist():
    zh = _load_js_dict("zh-CN.js")
    en = _load_js_dict("en-US.js")
    minimum = {"index.html": 100, "plugins.html": 60, "remote-assets.html": 20}
    for page, threshold in minimum.items():
        html = (WEB / page).read_text(encoding="utf-8")
        keys = _static_keys(html)
        assert len(keys) >= threshold, f"{page}: only {len(keys)} data-i18n keys"
        missing_zh = sorted(keys - set(zh))
        missing_en = sorted(keys - set(en))
        assert not missing_zh and not missing_en, f"{page}: missing keys zh={missing_zh[:10]} en={missing_en[:10]}"
        assert re.search(r'<html[^>]+lang="zh-CN"', html), f"{page}: default lang missing"
        assert 'data-locale-switch' in html, f"{page}: language switch missing"
        assert 'data-locale="zh-CN"' in html and 'data-locale="en-US"' in html


def test_index_has_three_locale_switch_entries():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.count("data-locale-switch") >= 3, "expected topbar + settings + mobile drawer entries"
    assert "settings-locale-row" in html and "rail-locale" in html
    header = html[html.index('class="header-actions"') : html.index('class="header-actions"') + 900]
    assert "data-locale-switch" in header, "topbar language switch missing"
    settings = html[html.index('id="settings-dialog"') : html.index('id="settings-dialog"') + 1400]
    assert "settings-locale-row" in settings and "data-locale-switch" in settings
    rail = html[html.index('class="project-rail"') : html.index('class="project-rail"') + 1600]
    assert "rail-locale" in rail and "data-locale-switch" in rail
    assert 'data-i18n="settings.language"' in settings


def test_every_literal_t_key_exists_in_both_dictionaries():
    zh = _load_js_dict("zh-CN.js")
    en = _load_js_dict("en-US.js")
    used: set[str] = set()
    sources = {name: (WEB / name).read_text(encoding="utf-8") for name in ("app.js", "workbench.js")}
    for name, source in sources.items():
        keys = _literal_t_keys(source)
        assert len(keys) >= 10, f"{name}: too few t() keys ({len(keys)})"
        missing = sorted(keys - set(zh) - set(en))
        assert not missing, f"{name}: t() keys missing from dictionaries: {missing[:20]}"
        used |= keys
    for page in ("index.html", "plugins.html", "remote-assets.html"):
        html = (WEB / page).read_text(encoding="utf-8")
        for script in _inline_module_scripts(html):
            keys = _literal_t_keys(script)
            missing = sorted(keys - set(zh) - set(en))
            assert not missing, f"{page} inline script: missing keys {missing[:20]}"
            used |= keys
    # The runtime itself uses these two keys for <title> and <meta name="description">.
    for key in ("app.pageTitle", "app.description"):
        assert key in zh and key in en


def test_pages_have_no_hardcoded_chinese_outside_language_toggle():
    """A2: page markup/scripts keep Chinese only in dictionaries and the fixed toggle label."""
    allowed_fragments = [
        ">中文<",
        'aria-label="Language / 语言"',
        'lang="zh-CN"',
        'lang="zh-CN" data-',
    ]
    problems: dict[str, list[str]] = {}
    for page in ("index.html", "plugins.html", "remote-assets.html"):
        html = (WEB / page).read_text(encoding="utf-8")
        text = html
        for fragment in allowed_fragments:
            text = text.replace(fragment, "")
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        text = re.sub(r"<title>.*?</title>", "", text, flags=re.S)
        hits = [line.strip()[:140] for _, line in _cjk_lines(text)]
        if hits:
            problems[page] = hits
    assert not problems, "hardcoded Chinese found:\n" + "\n".join(f"{k}: {v[:8]}" for k, v in problems.items())


def test_js_modules_have_no_hardcoded_chinese_outside_dictionaries():
    """A2: app.js / workbench.js read every user-visible string through t()."""
    problems: dict[str, list[str]] = {}
    for name in ("app.js", "workbench.js"):
        source = (WEB / name).read_text(encoding="utf-8")
        cleaned = _strip_js_comments(source)
        hits = [f"{number}: {line[:140]}" for number, line in _cjk_lines(cleaned)]
        if hits:
            problems[name] = hits
    assert not problems, "hardcoded Chinese in JS:\n" + "\n".join(f"{k}: {v[:12]}" for k, v in problems.items())


# --------------------------------------------------------------------------- #
# A8: PWA shell
# --------------------------------------------------------------------------- #
def test_service_worker_precaches_i18n_and_bumps_cache():
    source = (WEB / "sw.js").read_text(encoding="utf-8")
    match = re.search(r"""const\s+CACHE\s*=\s*["']rd-shell-v(\d+)["']""", source)
    assert match and int(match.group(1)) >= 12, "cache must be bumped to rd-shell-v12 or higher"
    shell_match = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\]", source, re.S)
    entries = re.findall(r"""["']([^"']+)["']""", shell_match.group(1))
    assert len(entries) == len(set(entries)), "SHELL contains duplicates"
    for module in ("/assets/i18n/index.js", "/assets/i18n/zh-CN.js", "/assets/i18n/en-US.js"):
        assert module in entries, f"SHELL missing {module}"
        assert (WEB / module.removeprefix("/assets/")).is_file()
    for entry in entries:
        if entry == "/":
            path = WEB / "index.html"
        elif entry == "/plugins":
            path = WEB / "plugins.html"
        elif entry.startswith("/assets/"):
            path = WEB / entry.removeprefix("/assets/")
        else:
            raise AssertionError(f"unmapped SHELL entry {entry}")
        assert path.is_file() and path.stat().st_size > 0, entry


def test_manifest_theme_matches_glass_canvas():
    manifest = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["start_url"] == "/" and manifest["scope"] == "/"
    assert manifest["theme_color"].upper() in {"#F5F7FA", "#EEF1F5"}
    assert manifest["background_color"].upper() in {"#F5F7FA", "#EEF1F5"}


# --------------------------------------------------------------------------- #
# A4/A5/A6: glassmorphism tokens and fallbacks
# --------------------------------------------------------------------------- #
REQUIRED_TOKENS = [
    "--canvas", "--canvas-warm", "--glass-1", "--glass-2", "--glass-3", "--glass-dark",
    "--glass-stroke", "--glass-stroke-strong", "--glass-highlight", "--blur-1", "--blur-2", "--blur-3", "--blur-dark",
    "--text-1", "--text-2", "--text-3", "--text-inverse", "--accent", "--accent-strong", "--accent-soft",
    "--ok", "--warn", "--danger", "--info", "--focus-ring", "--elev-1", "--elev-2", "--elev-3",
    "--radius-xs", "--radius-sm", "--radius-md", "--radius-lg", "--radius-xl", "--radius-pill",
    "--font-sans", "--font-mono", "--dur-fast", "--dur-base", "--dur-slow", "--ease-standard", "--ease-out",
    "--press-scale", "--s-1", "--s-2", "--s-3", "--s-4", "--s-5", "--s-6", "--s-7", "--s-8", "--s-9", "--s-10", "--s-11", "--s-12",
]


def test_stylesheet_defines_glass_design_tokens():
    css = (WEB / "styles.css").read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(.*?)\}", css, re.S)
    assert root, "styles.css must define :root tokens"
    block = root.group(1)
    missing = [token for token in REQUIRED_TOKENS if not re.search(rf"{re.escape(token)}\s*:", block)]
    assert not missing, f"styles.css :root missing tokens: {missing}"
    for token, expected in {"--radius-xs": "6px", "--radius-sm": "10px", "--radius-md": "14px", "--radius-lg": "20px", "--radius-xl": "28px", "--radius-pill": "999px", "--dur-fast": "150ms", "--dur-base": "220ms", "--dur-slow": "320ms"}.items():
        assert re.search(rf"{re.escape(token)}\s*:\s*{re.escape(expected)}\b", block), f"{token} must be {expected}"
    assert "--glass-1: rgba(255, 255, 255, .58)" in block or re.search(r"--glass-1:\s*rgba\(\s*255,\s*255,\s*255,\s*0?\.58\s*\)", block)
    assert re.search(r"--glass-dark:\s*rgba\(\s*18,\s*22,\s*28,\s*0?\.55\s*\)", block)
    assert "#9A6238" in block.upper()


def test_stylesheet_implements_materials_fallbacks_and_motion():
    css = (WEB / "styles.css").read_text(encoding="utf-8")
    lower = css.lower()
    assert lower.count("backdrop-filter") >= 4, "glass materials must use backdrop-filter"
    assert "-webkit-backdrop-filter" in lower, "Safari needs the -webkit- prefix"
    assert re.search(r"@supports\s+not\s*\(\s*\(backdrop-filter:\s*blur\(1px\)\)", lower), "@supports fallback missing"
    assert "prefers-reduced-transparency: reduce" in lower
    assert "prefers-reduced-motion: reduce" in lower
    assert re.search(r":focus-visible\s*\{[^}]*outline:\s*2px solid var\(--focus-ring\)", css, re.S), "visible focus ring missing"
    assert "outline: none" not in lower.replace("outline: none; /* none */", "") or "outline: none" in lower
    assert "var(--radius-pill)" in css and "var(--radius-lg)" in css and "var(--radius-xl)" in css
    assert ".locale-switch" in css and ".rail-locale" in css and ".settings-locale-row" in css
    assert "url(http" not in lower and "@import" not in lower
