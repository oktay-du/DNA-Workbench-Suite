import type { SuiteClient } from "./api";
import { el } from "./dom";

export type ProfilePerson = { id: string; label?: string; name?: string };
export type PanelContext = {
  client: SuiteClient;
  person: () => string;
  people: () => ProfilePerson[];
  guard: (operation: () => Promise<void>) => Promise<void>;
  t: (key: string) => string;
  localize: (element: HTMLElement) => void;
  profilesChanged: (preferred?: string) => Promise<void>;
  showJob: (job: string) => Promise<void>;
  openWorkflow: (task: string, prefill?: Record<string, string | string[]>, forceRerun?: boolean) => void;
  pick: (directory: boolean, multiple: boolean) => Promise<string | string[] | null>;
};

export function profilePanel(title: string) {
  const panel = el("details", {}, [el("summary", { label: title })]);
  const fields = el("fieldset");
  panel.append(fields);
  return { panel, fields };
}

export function actionButton(label: string, run: () => void): HTMLButtonElement {
  const button = el("button", { type: "button", label });
  button.addEventListener("click", run);
  return button;
}

export function statusLine(): HTMLElement {
  return el("p", { className: "muted", role: "status" });
}

export function labeledInput(title: string, input: HTMLElement): HTMLLabelElement {
  return el("label", { className: "panel-field" }, [el("span", { label: title }), input]);
}
