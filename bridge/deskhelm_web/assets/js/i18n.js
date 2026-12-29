// The page's language (ADR 0082). Chinese text is the key of the English
// catalog. The language is fixed while the page is open; changing it reloads.

import { ENGLISH } from "./english.js";

const LANGUAGE_KEY = "deskhelm-web-language";

function stored() {
  try {
    return window.localStorage.getItem(LANGUAGE_KEY);
  } catch (error) {
    return null;
  }
}

export const LANGUAGE_CHOICE = ["zh", "en"].includes(stored()) ? stored() : "system";
export const LANGUAGE = LANGUAGE_CHOICE !== "system" ? LANGUAGE_CHOICE
  : /^zh\b/i.test(navigator.language || "") ? "zh" : "en";
export const LOCALE = LANGUAGE === "zh" ? "zh-CN" : "en";
export const LANGUAGE_HEADER = { "Accept-Language": LANGUAGE };

// An English entry that counts is a pair: for one, and for any other number.
export function t(text, values) {
  let said = LANGUAGE === "zh" ? text : ENGLISH[text] || text;
  if (Array.isArray(said)) said = said[values.n === 1 ? 0 : 1];
  return values ? said.replace(/\{(\w+)\}/g, (whole, name) => (name in values ? String(values[name]) : whole)) : said;
}

// Whether the choice could be kept.
export function storeLanguage(choice) {
  try {
    if (choice === "system") window.localStorage.removeItem(LANGUAGE_KEY);
    else window.localStorage.setItem(LANGUAGE_KEY, choice);
    return true;
  } catch (error) {
    return false;
  }
}

// The words written in index.html.
export function translatePage() {
  document.documentElement.lang = LOCALE;
  if (LANGUAGE === "zh") return;
  for (const node of document.querySelectorAll("[aria-label], [placeholder], [title]")) {
    for (const name of ["aria-label", "placeholder", "title"]) {
      if (node.hasAttribute(name)) node.setAttribute(name, t(node.getAttribute(name)));
    }
  }
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const text = texts.currentNode.data.trim();
    if (text in ENGLISH) texts.currentNode.data = texts.currentNode.data.replace(text, t(text));
  }
}
