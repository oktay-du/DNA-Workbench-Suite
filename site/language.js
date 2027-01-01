(() => {
  const tour = document.getElementById("tour-language");
  const link = document.getElementById("tour-link");
  if (tour && link) {
    const updateTour = () => {
      link.href = "guide.html?lang=" + encodeURIComponent(tour.value) + "#tour";
    };
    tour.addEventListener("change", updateTour);
    updateTour();
    document.getElementById("tour-language-control").hidden = false;
    return;
  }

  const picker = document.getElementById("site-language");
  if (!picker) return;

  const options = new Map(Array.from(picker.options, (option) => [option.value, option]));
  const localeIds = new Map(Array.from(options.keys(), (id) => [id.toLowerCase(), id]));
  const status = document.getElementById("language-status");
  const messages = [];
  for (const [selector, attribute] of [
    ["data-i18n", null],
    ["data-i18n-alt", "alt"],
    ["data-i18n-aria-label", "aria-label"],
    ["data-i18n-content", "content"],
  ]) {
    for (const element of document.querySelectorAll(`[${selector}]`)) {
      messages.push({
        element,
        attribute,
        key: element.getAttribute(selector),
        english: attribute ? element.getAttribute(attribute) : element.textContent,
      });
    }
  }

  const english = Object.fromEntries(messages.map(({ key, english }) => [key, english]));
  let current = "en";
  let pending;

  function savedLanguage() {
    try {
      return localStorage.getItem("dna-workbench-website-language");
    } catch {
      return null;
    }
  }

  function saveLanguage(language) {
    try {
      localStorage.setItem("dna-workbench-website-language", language);
    } catch {
      // The URL still preserves the selection when storage is unavailable.
    }
  }

  async function setLanguage(language, remember) {
    if (!options.has(language)) return;
    pending?.abort();
    const attempt = new AbortController();
    pending = attempt;
    status.hidden = true;
    try {
      let copy = english;
      if (language !== "en") {
        const path = new URL(`i18n/${language}.json`, document.baseURI);
        const response = await fetch(path, { signal: attempt.signal });
        if (!response.ok) throw new Error("Missing translation");
        copy = await response.json();
        if (messages.some(({ key }) => typeof copy[key] !== "string" || !copy[key].trim())) {
          throw new Error("Incomplete translation");
        }
      }
      if (pending !== attempt) return;

      for (const { element, attribute, key } of messages) {
        if (attribute) element.setAttribute(attribute, copy[key]);
        else element.textContent = copy[key];
      }
      document.documentElement.lang = language;
      document.documentElement.dir = options.get(language).dir;
      picker.value = language;
      current = language;
    } catch {
      if (pending === attempt) {
        picker.value = current;
        status.hidden = false;
      }
      return;
    } finally {
      if (pending === attempt) pending = undefined;
    }
    if (remember) {
      saveLanguage(language);
      try {
        const url = new URL(location.href);
        url.searchParams.set("lang", language);
        history.replaceState(history.state, "", url);
      } catch {
        // The translation is already visible even if URL changes are blocked.
      }
    }
  }

  picker.addEventListener("change", () => setLanguage(picker.value, true));
  const query = new URLSearchParams(location.search).get("lang");
  const linked = localeIds.get(query?.toLowerCase());
  const initial = linked ?? localeIds.get(savedLanguage()?.toLowerCase());
  if (initial) setLanguage(initial, Boolean(linked));
})();
