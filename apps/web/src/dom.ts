export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Record<string, string> = {},
  children: Array<Node | string> = [],
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "className") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "label") setLabel(node, value);
    else {
      node.setAttribute(key, value);
      if (key === "aria-label" || key === "placeholder") {
        node.setAttribute("data-message-" + key, value);
      }
    }
  }
  node.append(...children);
  return node;
}

export function setLabel(node: HTMLElement, label: string): void {
  node.dataset.message = label;
  node.textContent = label;
}

export function localize(root: HTMLElement, messages: Record<string, string>): void {
  const selectors = "[data-message], [data-message-aria-label], [data-message-placeholder]";
  const attributes = ["aria-label", "placeholder"] as const;
  const nodes = root.matches(selectors) ? [root, ...root.querySelectorAll<HTMLElement>(selectors)] :
    root.querySelectorAll<HTMLElement>(selectors);
  for (const node of nodes) {
    const label = node.dataset.message;
    if (label) node.textContent = messages[label] ?? label;
    for (const attribute of attributes) {
      const key = node.getAttribute("data-message-" + attribute);
      if (key) node.setAttribute(attribute, messages[key] ?? key);
    }
  }
}
