/* Residential Design i18n runtime (ZX-HCI-UI-001 v1.0).
 *
 * Zero dependencies, no network access, no remote fonts. The dictionaries are
 * plain ES modules generated from handoff/hci/i18n-parts/*.json so they can be
 * precached by the service worker and used offline.
 *
 * Public API
 *   t(key, params)                 translate a key, interpolate {name}, pick plural forms
 *   setLocale(locale)              switch language, persist, re-apply static DOM
 *   getLocale() / detectLocale()   current / initial locale
 *   initI18n()                     detect + apply static DOM + bind switchers
 *   onLocaleChange(fn)             subscribe to runtime switches (returns unsubscribe)
 *   applyStatic(root)              translate [data-i18n] and [data-i18n-attr]
 *   formatNumber / formatDate / formatRelativeTime
 *
 * Locale resolution: URL ?lang=  >  localStorage["rd.ui.locale"]  >  navigator.language
 * A URL override is never written back to storage unless the user actively switches.
 */

import zhCN from "./zh-CN.js";
import enUS from "./en-US.js";

export const SUPPORTED_LOCALES = ["zh-CN", "en-US"];
export const DEFAULT_LOCALE = "zh-CN";
export const LOCALE_STORAGE_KEY = "rd.ui.locale";
export const LOCALE_CHANGE_EVENT = "rd:locale-change";

const DICTIONARIES = { "zh-CN": zhCN, "en-US": enUS };
const listeners = new Set();
const missingKeys = new Set();

function safeStorageGet(key) {
  try {
    return typeof localStorage !== "undefined" ? localStorage.getItem(key) : null;
  } catch {
    return null;
  }
}

function safeStorageSet(key, value) {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(key, value);
  } catch {
    /* storage may be disabled (private mode, sandboxed iframe); switching still works */
  }
}

/** Map loose tags (zh, zh-Hans-CN, en, en-GB, en-US) onto a supported locale. */
export function normalizeLocale(raw) {
  if (typeof raw !== "string") return null;
  const tag = raw.trim().toLowerCase().replace(/_/g, "-");
  if (!tag) return null;
  if (tag === "zh" || tag.startsWith("zh-")) return "zh-CN";
  if (tag === "en" || tag.startsWith("en-")) return "en-US";
  return null;
}

function urlLocale() {
  try {
    if (typeof location === "undefined") return null;
    const raw = new URLSearchParams(location.search).get("lang");
    return raw ? normalizeLocale(raw) : null;
  } catch {
    return null;
  }
}

export function detectLocale() {
  const fromUrl = urlLocale();
  if (fromUrl) return fromUrl;
  const stored = normalizeLocale(safeStorageGet(LOCALE_STORAGE_KEY));
  if (stored) return stored;
  try {
    const nav = typeof navigator !== "undefined" ? navigator.language : "";
    if (nav) return normalizeLocale(nav) || "en-US";
  } catch {
    /* ignore */
  }
  return DEFAULT_LOCALE;
}

let currentLocale = detectLocale();

export function getLocale() {
  return currentLocale;
}

export function formatNumber(value, options) {
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value ?? "");
  try {
    return new Intl.NumberFormat(currentLocale, options).format(number);
  } catch {
    return String(number);
  }
}

export function formatDate(value, options) {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value ?? "");
  try {
    return new Intl.DateTimeFormat(currentLocale, options || { dateStyle: "medium", timeStyle: "short" }).format(date);
  } catch {
    return date.toISOString();
  }
}

export function formatRelativeTime(value, unit = "minute") {
  const target = value instanceof Date ? value : new Date(value);
  const delta = (target.getTime() - Date.now()) / 1000;
  const divisors = { second: 1, minute: 60, hour: 3600, day: 86400 };
  const divisor = divisors[unit] || 60;
  try {
    return new Intl.RelativeTimeFormat(currentLocale, { numeric: "auto" }).format(Math.round(delta / divisor), unit);
  } catch {
    return String(value ?? "");
  }
}

function interpolate(template, params) {
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (match, name) => {
    if (!(name in params) || params[name] === undefined || params[name] === null) return match;
    const value = params[name];
    return typeof value === "number" && name === "count" ? formatNumber(value) : String(value);
  });
}

/**
 * Translate a key.
 * Plural forms use Intl.PluralRules: define `${key}__one` / `${key}__other`
 * alongside the base key and pass `{ count }`. The base key stays the fallback.
 */
export function t(key, params) {
  const dict = DICTIONARIES[currentLocale] || DICTIONARIES[DEFAULT_LOCALE];
  let template;
  if (params && typeof params.count === "number") {
    let category = "other";
    try {
      category = new Intl.PluralRules(currentLocale).select(params.count);
    } catch {
      category = params.count === 1 ? "one" : "other";
    }
    template = dict[`${key}__${category}`] ?? dict[`${key}__other`];
  }
  if (template === undefined) template = dict[key];
  if (template === undefined) {
    // Fall back to the default locale so a partially translated locale never shows raw keys.
    template = DICTIONARIES[DEFAULT_LOCALE][key];
  }
  if (template === undefined) {
    if (!missingKeys.has(key)) {
      missingKeys.add(key);
      if (typeof console !== "undefined") console.warn(`[i18n] missing key: ${key}`);
    }
    return key;
  }
  return interpolate(template, params);
}

/** True when the key (or one of its plural variants) exists in the given locale. */
export function hasKey(key, locale = currentLocale) {
  const dict = DICTIONARIES[locale];
  if (!dict) return false;
  return Object.prototype.hasOwnProperty.call(dict, key);
}

export function onLocaleChange(listener) {
  if (typeof listener !== "function") return () => {};
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function syncSwitchers(root = document) {
  for (const group of root.querySelectorAll("[data-locale-switch]")) {
    for (const button of group.querySelectorAll("[data-locale]")) {
      const active = normalizeLocale(button.dataset.locale) === currentLocale;
      button.setAttribute("aria-pressed", active ? "true" : "false");
      button.classList.toggle("active", active);
    }
  }
}

/** Translate static markup: [data-i18n] for text, [data-i18n-attr] for attributes. */
export function applyStatic(root = document) {
  if (!root || typeof root.querySelectorAll !== "function") return;
  for (const element of root.querySelectorAll("[data-i18n]")) {
    const key = element.getAttribute("data-i18n");
    if (!key) continue;
    const translated = t(key);
    if (element.textContent !== translated) element.textContent = translated;
  }
  for (const element of root.querySelectorAll("[data-i18n-attr]")) {
    const spec = element.getAttribute("data-i18n-attr") || "";
    for (const pair of spec.split(";")) {
      const separator = pair.indexOf(":");
      if (separator < 1) continue;
      const attr = pair.slice(0, separator).trim();
      const key = pair.slice(separator + 1).trim();
      if (!attr || !key) continue;
      const translated = t(key);
      if (element.getAttribute(attr) !== translated) element.setAttribute(attr, translated);
    }
  }
  if (typeof document !== "undefined") {
    const rootElement = document.documentElement;
    const titleKey = rootElement?.dataset?.titleKey || "app.pageTitle";
    if (hasKey(titleKey, currentLocale)) document.title = t(titleKey);
    const description = document.querySelector('meta[name="description"]');
    if (description && !description.hasAttribute("data-i18n-attr") && hasKey("app.description", currentLocale)) {
      description.setAttribute("content", t("app.description"));
    }
    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) {
      const light = currentLocale === "zh-CN" ? themeColor.dataset.lightZh : themeColor.dataset.lightEn;
      if (light) themeColor.setAttribute("content", light);
    }
  }
}

/** Bind every [data-locale-switch] group: click + Left/Right arrow keys. */
export function mountLocaleSwitchers(root = document) {
  if (!root || typeof root.querySelectorAll !== "function") return;
  for (const group of root.querySelectorAll("[data-locale-switch]")) {
    if (group.dataset.localeBound === "1") continue;
    group.dataset.localeBound = "1";
    const buttons = () => [...group.querySelectorAll("[data-locale]")];
    group.addEventListener("click", (event) => {
      const button = event.target.closest("[data-locale]");
      if (!button || !group.contains(button)) return;
      const locale = normalizeLocale(button.dataset.locale);
      if (locale) setLocale(locale);
    });
    group.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      const list = buttons();
      const index = list.indexOf(document.activeElement);
      if (index === -1) return;
      event.preventDefault();
      const next = list[(index + (event.key === "ArrowRight" ? 1 : -1) + list.length) % list.length];
      next.focus();
      const locale = normalizeLocale(next.dataset.locale);
      if (locale) setLocale(locale);
    });
  }
  syncSwitchers(root);
}

/**
 * Switch the active locale at runtime without reloading the page.
 * Active switches persist to localStorage and update the shareable ?lang= param.
 */
export function setLocale(locale, options = {}) {
  const normalized = normalizeLocale(locale);
  if (!normalized) return currentLocale;
  const changed = normalized !== currentLocale;
  currentLocale = normalized;
  if (options.persist !== false) {
    safeStorageSet(LOCALE_STORAGE_KEY, normalized);
    try {
      if (typeof location !== "undefined" && typeof history !== "undefined") {
        const url = new URL(location.href);
        url.searchParams.set("lang", normalized === "zh-CN" ? "zh" : "en");
        history.replaceState(history.state, "", url.toString());
      }
    } catch {
      /* history may be unavailable in sandboxed frames */
    }
  }
  if (typeof document !== "undefined") {
    document.documentElement.lang = normalized;
    document.documentElement.dir = "ltr";
    applyStatic(document);
    mountLocaleSwitchers(document);
  }
  if (changed || options.force) {
    for (const listener of [...listeners]) {
      try {
        listener(normalized);
      } catch (error) {
        if (typeof console !== "undefined") console.error("[i18n] listener failed", error);
      }
    }
    if (typeof document !== "undefined" && typeof CustomEvent !== "undefined") {
      document.dispatchEvent(new CustomEvent(LOCALE_CHANGE_EVENT, { detail: { locale: normalized } }));
    }
  }
  return currentLocale;
}

/** Initialise: set <html lang>, translate static markup and bind switchers. */
export function initI18n(root) {
  const scope = root || (typeof document !== "undefined" ? document : null);
  if (typeof document !== "undefined") {
    document.documentElement.lang = currentLocale;
    document.documentElement.dir = "ltr";
  }
  if (scope) {
    mountLocaleSwitchers(scope);
    applyStatic(scope);
  }
  return currentLocale;
}

// Keep multiple tabs/windows in sync when another tab switches language.
if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("storage", (event) => {
    if (event.key !== LOCALE_STORAGE_KEY || !event.newValue) return;
    const next = normalizeLocale(event.newValue);
    if (next && next !== currentLocale) setLocale(next, { persist: false, force: true });
  });
}

export default { t, initI18n, setLocale, getLocale, detectLocale, normalizeLocale, onLocaleChange, applyStatic, mountLocaleSwitchers, formatNumber, formatDate, formatRelativeTime, hasKey };
