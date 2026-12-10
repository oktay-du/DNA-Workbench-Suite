import { expect, test } from "bun:test";
import { el, localize } from "../src/dom";

test("UI labels and values remain text when they contain markup characters", () => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "document");
  const source = "<em>Sample & result</em>";
  const node = {
    textContent: "",
    dataset: {} as Record<string, string>,
    attributes: new Map<string, string>(),
    append() {},
    setAttribute(key: string, value: string) { this.attributes.set(key, value); },
    getAttribute(key: string) { return this.attributes.get(key); },
    matches() { return true; },
    querySelectorAll() { return []; },
  };
  Object.defineProperty(globalThis, "document", {
    configurable: true,
    value: { createElement: () => node },
  });
  try {
    el("option", { value: source, text: source });
    expect(node.textContent).toBe(source);
    expect(node.attributes.get("value")).toBe(source);
    const label = el("span", { label: "Fixture", "aria-label": "Fixture" });
    localize(label, { Fixture: source });
    expect(node.textContent).toBe(source);
    expect(node.attributes.get("aria-label")).toBe(source);
  } finally {
    if (previous) Object.defineProperty(globalThis, "document", previous);
    else Reflect.deleteProperty(globalThis, "document");
  }
});
