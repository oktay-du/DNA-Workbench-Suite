import type { SuiteClient } from "./api";
import { el, setLabel } from "./dom";

type Field = {
  key: string;
  label: string;
  kind: "file" | "folder" | "choice" | "text";
  required?: boolean;
  multi?: boolean;
  default?: string;
  choices?: string[];
  help?: string;
};

export type Workflow = {
  id: string;
  title: string;
  category: string;
  help?: string;
  tools?: string;
  fields: Field[];
};

type Requirements = {
  ready: boolean;
  requirements: Array<{
    id: string; state: string; installed?: boolean; installable?: boolean;
    version?: string; license_notice?: string;
  }>;
};

type Options = {
  client: SuiteClient;
  person: () => string;
  guard: (operation: () => Promise<void>) => Promise<void>;
  translate: (key: string) => string;
  localize: (root: HTMLElement) => void;
  pick: (directory: boolean, multiple: boolean) => Promise<string | string[] | null>;
  openClassic: (route: string) => Promise<void>;
  showJob: (job: string) => Promise<void>;
};

const CLASSIC_ROUTES: Readonly<Record<string, string>> = {
  family: "family", visual: "ancestry", profile_view: "profile", import: "intake",
};

type Prefill = Record<string, string | string[]>;
const uniquePaths = (lines: string[]) => [...new Set(lines.map((line) => line.trim()).filter(Boolean))];
const searchText = (text: string) => text.toLocaleLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

export function workflowPanel(options: Options) {
  const panel = el("details", {}, [el("summary", { label: "Workflows" })]);
  const fields = el("fieldset");
  const filter = el("input", { type: "search", "aria-label": "Search tools & workflows", placeholder: "Search tools & workflows" });
  const noMatches = el("p", { hidden: "", role: "status", className: "muted", label: "No results yet." });
  const select = el("select", { "aria-label": "Workflows" });
  const description = el("p", { className: "muted" });
  const inputs = el("div", { className: "workflow-inputs" });
  const dependencies = el("div", { className: "workflow-inputs" });
  const dependencyStatus = el("p", { role: "status", className: "muted" });
  const status = el("p", { id: "workflow-input-status", role: "status", className: "muted" });
  const check = el("button", { type: "button", label: "Check dependencies" });
  const review = el("button", { type: "button", label: "Review changes" });
  const launch = el("button", { type: "button", label: "Start job" });
  const classic = el("button", { type: "button", label: "Open with active profile" });
  fields.append(filter, noMatches, select, description, inputs,
    el("div", { className: "actions" }, [check, review, launch, classic]), status, dependencyStatus, dependencies);
  panel.append(fields);

  let catalog: Workflow[] = [];
  let current: Workflow | undefined;
  let values: Record<string, string | string[]> = {};
  let reviewed = false;
  let dependencyReady: boolean | undefined;
  let reviewIssues: string[] = [];
  let revision = 0;
  let rerun = false;

  function sync(): void {
    const classicRoute = current && CLASSIC_ROUTES[current.id];
    classic.hidden = !classicRoute;
    review.hidden = Boolean(classicRoute);
    launch.hidden = Boolean(classicRoute);
    check.disabled = !current;
    review.disabled = !current;
    launch.disabled = !current || !reviewed || dependencyReady === false;
  }

  function say(node: HTMLElement, key: string): void {
    setLabel(node, key);
    options.localize(node);
  }

  function clearReview(): void {
    reviewed = false;
    reviewIssues = [];
    revision += 1;
    delete status.dataset.message;
    status.textContent = "";
    for (const field of inputs.querySelectorAll("[aria-invalid]")) {
      field.removeAttribute("aria-invalid");
      field.removeAttribute("aria-describedby");
    }
    sync();
  }

  function update(key: string, value: string | string[]): void {
    if (value.length) values[key] = value;
    else delete values[key];
    clearReview();
  }

  function showWorkflow(): void {
    current = catalog.find((task) => task.id === select.value);
    values = {};
    rerun = false;
    dependencyReady = undefined;
    delete dependencyStatus.dataset.message;
    dependencyStatus.textContent = "";
    dependencies.replaceChildren();
    inputs.replaceChildren();
    delete description.dataset.message;
    description.textContent = "";
    clearReview();
    if (!current) return;
    if (current.help) setLabel(description, current.help);
    if (CLASSIC_ROUTES[current.id]) {
      options.localize(panel);
      return;
    }
    for (const field of current.fields) {
      const row = el("div");
      const fieldId = "workflow-field-" + field.key;
      const label = el("label", { for: fieldId, label: field.label });
      if (field.default && field.key !== "storage_mode" && !field.multi &&
          (field.kind !== "choice" || field.choices?.includes(field.default))) {
        values[field.key] = field.default;
      }
      const multiple = Boolean(field.multi);
      const control = multiple
        ? el("textarea", { id: fieldId })
        : field.kind === "choice"
        ? el("select", { id: fieldId }, [
          el("option", { value: "" }),
          ...(field.choices ?? []).map((value) => el("option", { value, label: value })),
        ])
        : el("input", { id: fieldId, type: "text" });
      control.value = String(values[field.key] ?? "");
      control.setAttribute("aria-required", String(Boolean(field.required)));
      control.addEventListener("input", () => update(field.key,
        multiple ? uniquePaths(control.value.split(/\r?\n/)) : control.value.trim()));
      row.append(label, control);
      if (field.kind === "folder" || field.kind === "file") {
        const pick = el("button", { type: "button", className: "secondary", label: "Choose a local path" });
        pick.hidden = !options.client.usesDesktopBridge;
        pick.addEventListener("click", () => void options.guard(async () => {
          const task = current;
          const person = options.person();
          const chosen = await options.pick(field.kind === "folder", multiple);
          if (!chosen || task !== current || person !== options.person() || !control.isConnected) return;
          const paths = uniquePaths(Array.isArray(chosen) ? chosen : [chosen]);
          if (!paths.length) return;
          update(field.key, multiple ? paths : paths[0]);
          control.value = multiple ? paths.join("\n") : paths[0];
        }));
        row.append(pick);
      }
      if (field.help) row.append(el("small", { className: "muted", label: field.help }));
      inputs.append(row);
    }
    options.localize(panel);
  }

  function listWorkflows(): void {
    const selected = select.value;
    const terms = searchText(filter.value.trim()).split(/\s+/);
    const matches = catalog.filter((task) => {
      const searchable = searchText([
        task.id, task.title, task.tools, task.category, options.translate(task.title), options.translate(task.category),
      ].join(" "));
      return terms.every((term) => searchable.includes(term));
    });
    const visible = current && current.id === selected && catalog.some((task) => task.id === selected) &&
      !matches.some((task) => task.id === selected) ? [current, ...matches] : matches;
    noMatches.hidden = matches.length > 0;
    select.replaceChildren(el("option", { value: "", label: matches.length ? "Workflows" : "No results yet." }));
    const groups = new Map<string, HTMLOptGroupElement>();
    for (const task of visible) {
      let group = groups.get(task.category);
      if (!group) {
        group = el("optgroup");
        group.label = options.translate(task.category);
        groups.set(task.category, group);
        select.append(group);
      }
      group.append(el("option", { value: task.id, label: task.title }));
    }
    select.value = visible.some((task) => task.id === selected) ? selected : "";
    if (current && current.id !== select.value) showWorkflow();
    options.localize(panel);
  }

  select.addEventListener("change", showWorkflow);
  filter.addEventListener("input", listWorkflows);
  classic.addEventListener("click", () => void options.guard(async () => {
    if (current) await options.openClassic(CLASSIC_ROUTES[current.id]);
  }));
  check.addEventListener("click", () => void options.guard(async () => {
    const task = current;
    if (!task) return;
    const requirements = await options.client.execute<Requirements>("dependency.status", { task: task.id });
    if (current !== task) return;
    dependencyReady = requirements.ready;
    sync();
    say(dependencyStatus, requirements.ready ? "✓ ready" : "Check dependencies");
    dependencies.replaceChildren();
    for (const item of requirements.requirements) {
      const row = el("div", {}, [
        el("strong", { text: item.version ? `${item.id} · ${item.version}` : item.id }),
        el("p", { label: item.state }),
      ]);
      if (item.license_notice) row.append(el("p", { label: item.license_notice }));
      if (!item.installed && item.installable) {
        const install = el("button", { type: "button", label: "Install with reviewed recipe" });
        install.addEventListener("click", () => {
          const notice = item.license_notice ? options.translate(item.license_notice) : "";
          if (!window.confirm([notice, options.translate("Install with reviewed recipe")].filter(Boolean).join("\n\n"))) return;
          void options.guard(async () => {
            await options.client.execute("dependency.install", { tool: item.id, license_reviewed: Boolean(item.license_notice) });
            install.disabled = true;
            if (current === task) say(dependencyStatus, "Download is tracked in Plugins.");
          });
        });
        row.append(install);
      }
      dependencies.append(row);
    }
    options.localize(dependencies);
  }));
  review.addEventListener("click", () => {
    let firstInvalid: HTMLElement | null = null;
    void options.guard(async () => {
      if (!current) return;
      clearReview();
      const reviewedRevision = revision;
      const person = options.person();
      const result = await options.client.execute<{
        accepted: boolean; inputs: Prefill;
        missing: Array<{ field: string; label: string }>; errors: Array<{ field: string; message: string }>;
      }>("tool.inputs", { person, task: current.id, inputs: { ...values }, phase: "ready" });
      if (revision !== reviewedRevision || options.person() !== person) return;
      if (!result.accepted) {
        for (const issue of [...result.missing, ...result.errors]) {
          const control = inputs.querySelector<HTMLElement>("#workflow-field-" + CSS.escape(issue.field));
          if (!control) continue;
          control.setAttribute("aria-invalid", "true");
          control.setAttribute("aria-describedby", status.id);
          firstInvalid ??= control;
        }
        reviewIssues = [...result.missing.map((item) => item.label), ...result.errors.map((item) => item.message)];
        status.textContent = reviewIssues.map(options.translate).join(" · ");
        return;
      }
      for (const [key, value] of Object.entries(result.inputs ?? {})) {
        const control = inputs.querySelector<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(
          "#workflow-field-" + CSS.escape(key),
        );
        if (!control) continue;
        values[key] = value;
        control.value = Array.isArray(value) ? value.join("\n") : value;
      }
      reviewed = true;
      say(status, "Inputs accepted. Complete only remaining requirements.");
      sync();
    }).then(() => firstInvalid?.focus());
  });
  launch.addEventListener("click", () => void options.guard(async () => {
    if (!current || !reviewed || dependencyReady === false) return;
    const submittedRevision = revision;
    const person = options.person();
    const result = await options.client.execute<{ job?: string }>("workflow." + current.id, {
      person, inputs: { ...values }, ...(rerun ? { rerun: true } : {}),
    });
    if (revision !== submittedRevision || options.person() !== person) return;
    clearReview();
    if (result.job) await options.showJob(result.job);
  }));

  sync();
  return {
    panel,
    disable(disabled: boolean) { fields.disabled = disabled; },
    setCatalog(next: Workflow[]) {
      catalog = next;
      const previous = current;
      listWorkflows();
      const replacement = catalog.find((task) => task.id === select.value);
      if (previous && current === previous && JSON.stringify(previous) !== JSON.stringify(replacement)) {
        showWorkflow();
      }
    },
    refreshLabels() {
      listWorkflows();
      if (reviewIssues.length) status.textContent = reviewIssues.map(options.translate).join(" · ");
    },
    reset: showWorkflow,
    open(task: string, prefill: Prefill = {}, forceRerun = false) {
      if (!catalog.some((workflow) => workflow.id === task) || CLASSIC_ROUTES[task]) {
        throw new Error(options.translate("Rerun this local calculation in its comparison/family tool."));
      }
      filter.value = "";
      listWorkflows();
      select.value = task;
      showWorkflow();
      rerun = forceRerun;
      for (const field of current?.fields ?? []) {
        const value = prefill[field.key];
        if (typeof value !== "string" && (!Array.isArray(value) || !value.every((item) => typeof item === "string"))) continue;
        const control = inputs.querySelector<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(
          "#workflow-field-" + CSS.escape(field.key),
        );
        if (!control) continue;
        const paths = uniquePaths(Array.isArray(value) ? value : field.multi ? value.split(/\r?\n/) : [value]);
        if (!paths.length || (!field.multi && paths.length !== 1)) continue;
        if (field.kind === "choice" && !field.choices?.includes(paths[0])) continue;
        update(field.key, field.multi ? paths : paths[0]);
        control.value = field.multi ? paths.join("\n") : paths[0];
      }
      panel.open = true;
      panel.scrollIntoView({ block: "nearest" });
    },
  };
}
