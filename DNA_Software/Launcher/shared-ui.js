(function () {
  "use strict";
  const defaultLanguage = { id: "en", name: "English", flag: "gb" };
  let locale = {},
    languages = [defaultLanguage],
    scheduled = false,
    revision = 0;
  const dictionaries = new Map([["en", Promise.resolve({})]]);
  const original = new WeakMap(),
    attributes = new WeakMap();
  const pendingContent = new Set(),
    pendingAttributes = new Set();
  const attributeSelector = "[placeholder],[title],[aria-label],optgroup[label]";
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = "/shared-ui.css";
  document.head.append(css);
  function fetchJson(path) {
    return fetch(path).then((response) => {
      if (!response.ok) throw Error("Locale unavailable");
      return response.json();
    });
  }
  const ready = fetchJson("/Locales/languages.json")
    .then((value) => {
      if (Array.isArray(value)) languages = value;
    })
    .catch(() => {});
  function text(english) {
    return Object.hasOwn(locale, english) ? locale[english] : english;
  }
  function translateText(node) {
    if (node.parentElement?.closest('script,style,pre,code,textarea,[translate="no"]')) return;
    const value = node.nodeValue,
      prior = original.get(node);
    const english = prior && value === prior.rendered ? prior.english : value;
    const trimmed = english.trim();
    if (!trimmed) return;
    const rendered = english.replace(trimmed, () => text(trimmed));
    original.set(node, { english, rendered });
    if (value !== rendered) node.nodeValue = rendered;
  }
  function translateAttributes(element) {
    if (element.closest('[translate="no"]')) return;
    const saved = attributes.get(element) || {};
    const names = element.matches("optgroup") ? ["label"] : ["placeholder", "title", "aria-label"];
    for (const name of names) {
      const value = element.getAttribute(name);
      if (value === null) {
        delete saved[name];
        continue;
      }
      const prior = saved[name],
        english = prior && value === prior.rendered ? prior.english : value,
        rendered = text(english);
      saved[name] = { english, rendered };
      if (value !== rendered) element.setAttribute(name, rendered);
    }
    attributes.set(element, saved);
  }
  function translate(root) {
    if (root.nodeType === Node.TEXT_NODE) {
      translateText(root);
    } else if (root.nodeType === Node.ELEMENT_NODE && !root.closest('[translate="no"]')) {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) translateText(node);
      if (root.matches(attributeSelector)) translateAttributes(root);
      for (const element of root.querySelectorAll(attributeSelector)) translateAttributes(element);
    }
  }
  function insidePendingContent(node) {
    for (let ancestor = node; ancestor; ancestor = ancestor.parentNode)
      if (pendingContent.has(ancestor)) return true;
    return false;
  }
  function translateChanges() {
    scheduled = false;
    for (const node of pendingContent)
      if (document.body.contains(node) && !insidePendingContent(node.parentNode)) translate(node);
    for (const element of pendingAttributes)
      if (document.body.contains(element) && !insidePendingContent(element))
        translateAttributes(element);
    pendingContent.clear();
    pendingAttributes.clear();
  }
  async function apply(settings = {}) {
    const request = ++revision;
    document.documentElement.dataset.theme =
      settings.theme === "system"
        ? matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light"
        : settings.theme || "light";
    await ready;
    if (request !== revision) return;
    const chosen = languages.find((row) => row?.id === settings.language) || defaultLanguage;
    if (!dictionaries.has(chosen.id)) {
      dictionaries.set(
        chosen.id,
        fetchJson("/Locales/" + chosen.id + ".json").catch(() => {
          dictionaries.delete(chosen.id);
          return {};
        })
      );
    }
    const dictionary = await dictionaries.get(chosen.id);
    if (request !== revision) return;
    document.documentElement.lang = chosen.id;
    document.documentElement.dir = chosen.dir || "ltr";
    if (locale !== dictionary) {
      locale = dictionary;
      translate(document.body);
    }
  }
  window.DnaI18n = { text, apply, ready, languages: () => languages };
  try {
    apply(JSON.parse(localStorage.getItem("dna.appearance") || "{}"));
  } catch {
    apply();
  }
  window.addEventListener("message", (event) => {
    if (event.origin === location.origin && event.data?.action === "dna-appearance")
      apply(event.data);
  });
  new MutationObserver((changes) => {
    for (const { type, target, addedNodes, attributeName } of changes) {
      if (type === "childList") {
        for (const node of addedNodes) pendingContent.add(node);
      } else if (type === "characterData") {
        if (original.get(target)?.rendered !== target.nodeValue) pendingContent.add(target);
      } else if (attributeName === "translate") {
        pendingContent.add(target);
      } else if (
        attributes.get(target)?.[attributeName]?.rendered !== target.getAttribute(attributeName)
      ) {
        pendingAttributes.add(target);
      }
    }
    if (!scheduled && (pendingContent.size || pendingAttributes.size)) {
      scheduled = true;
      setTimeout(translateChanges, 30);
    }
  }).observe(document.body, {
    childList: true,
    subtree: true,
    characterData: true,
    attributes: true,
    attributeFilter: ["placeholder", "title", "aria-label", "label", "translate"],
  });
})();
