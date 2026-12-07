import { el } from "./dom";
import { actionButton, labeledInput, profilePanel, statusLine, type PanelContext } from "./profile-panels";

type Entry = {
  id: string; name: string; kind: string; bytes?: number; path: string;
  editable: boolean; available?: boolean; directory?: boolean; task?: string; job?: string;
  provider?: string; status?: string; provenance?: string; source_date?: string; outputs?: string[];
};
type Operation = { operation: string; names: string[]; status: string };
type Inventory = { file_count: number; bytes: number; entries: Entry[]; trash: Operation[] };
type FileAction = "rename" | "replace" | "delete";
type Plan = {
  token: string; action: FileAction; entries: Entry[]; warnings: string[];
  name?: string; replacement?: string; storage_mode: "copy" | "move";
};
const PAGE_SIZE = 40;

export function profileFiles(context: PanelContext) {
  const { panel, fields } = profilePanel("Profile file manager");
  const status = statusLine();
  const rows = el("ul", { className: "report-list file-list" });
  const searchLabel = "Search file, provider, status or source";
  const search = el("input", { type: "search", placeholder: searchLabel, "aria-label": searchLabel });
  const empty = el("p", { hidden: "", label: "No results yet.", role: "status" });
  const action = el("select", { "aria-label": "Type" }, [
    el("option", { value: "rename", label: "Rename" }),
    el("option", { value: "replace", label: "Replace" }),
    el("option", { value: "delete", label: "Move selection to trash" }),
  ]);
  const name = el("input", { type: "text", maxlength: "160" });
  const replacement = el("input", { type: "text" });
  const replacementMode = el("select", {}, [
    el("option", { value: "copy", label: "Copy replacement file" }),
    el("option", { value: "move", label: "Move replacement file" }),
  ]);
  const nameField = labeledInput("New name", name);
  const replacementFields = el("div", { className: "workflow-inputs" });
  const choose = actionButton("Choose files", () => void context.guard(async () => {
    const generation = profileGeneration;
    const selection = revision;
    const picked = await context.pick(false, false);
    if (generation === profileGeneration && selection === revision && typeof picked === "string") {
      replacement.value = picked;
      clearReview();
      syncOptions();
    }
  }));
  choose.hidden = !context.client.usesDesktopBridge;
  replacementFields.append(labeledInput("Replacement file: ", replacement), choose,
    labeledInput("Replacement file handling", replacementMode));

  const review = el("div", { className: "workflow-inputs" });
  const trash = el("details", {}, [el("summary", { label: "Profile trash" })]);
  const trashRows = el("ul", { className: "report-list file-list" });
  trash.append(trashRows);
  let inventory: Inventory | undefined;
  let selected = new Set<string>();
  let page = 0;
  let activePlan: Plan | undefined;
  let revision = 0;
  let loadRequest = 0;
  let profileGeneration = 0;

  const refresh = actionButton("Refresh view", () => void context.guard(() => load(true)));
  const previous = actionButton("Back", () => { page -= 1; renderRows(); });
  const next = actionButton("Continue", () => { page += 1; renderRows(); });
  const preview = actionButton("Review changes", () => void context.guard(requestPreview));
  const exportFiles = actionButton("Export", () => void context.guard(async () => {
    const generation = profileGeneration;
    const person = context.person();
    const result = await context.client.execute<{ files: string[] }>("profile.files.export_paths", {
      person, ids: [...selected],
    });
    if (currentProfile(person, generation)) context.openWorkflow("export", { files: result.files });
  }));
  const rerun = actionButton("Rerun", () => void context.guard(async () => {
    const entry = inventory?.entries.find((item) => selected.has(item.id));
    if (!entry?.job || !entry.task) return;
    const generation = profileGeneration;
    const person = context.person();
    const job = await context.client.execute<{ status?: { inputs?: Record<string, string | string[]> } }>(
      "job.read", { person, job: entry.job },
    );
    if (currentProfile(person, generation)) context.openWorkflow(entry.task, job.status?.inputs ?? {}, true);
  }));
  fields.append(
    el("div", { className: "actions" }, [refresh, search]), status, empty, rows,
    el("div", { className: "actions" }, [previous, next]),
    labeledInput("Type", action), nameField, replacementFields,
    el("div", { className: "actions" }, [preview, exportFiles, rerun]), review, trash,
  );

  function clearReview(): void {
    revision += 1;
    activePlan = undefined;
    review.replaceChildren();
  }

  function syncOptions(): void {
    const picked = inventory?.entries.filter((entry) => selected.has(entry.id)) ?? [];
    exportFiles.disabled = !picked.some((entry) =>
      entry.directory ? (entry.outputs?.length ?? 0) > 0 : entry.available !== false);
    rerun.disabled = picked.length !== 1 || !picked[0]?.job || !picked[0]?.task;
    nameField.hidden = action.value !== "rename";
    replacementFields.hidden = action.value !== "replace";
    preview.disabled = picked.length === 0 || (action.value !== "delete" && picked.length !== 1) ||
      (action.value === "replace" && (Boolean(picked[0]?.directory) || !replacement.value.trim())) ||
      (action.value === "rename" && !name.value.trim());
  }

  function matchingEntries(): Entry[] {
    const query = search.value.trim().toLocaleLowerCase();
    return inventory?.entries.filter((entry) =>
      [entry.name, entry.kind, entry.path, entry.provider, entry.status, entry.provenance, entry.source_date]
        .some((text) => text?.toLocaleLowerCase().includes(query))) ?? [];
  }

  function retainSelection(entries: Entry[]): void {
    const eligible = new Set(entries.filter((entry) => entry.editable).map((entry) => entry.id));
    for (const id of selected) if (!eligible.has(id)) selected.delete(id);
  }

  function resetEditFields(): void {
    name.value = inventory?.entries.find((entry) => selected.size === 1 && selected.has(entry.id))?.name ?? "";
    replacement.value = "";
    replacementMode.value = "copy";
  }

  function renderRows(): void {
    const entries = matchingEntries();
    page = Math.min(page, Math.max(0, Math.ceil(entries.length / PAGE_SIZE) - 1));
    const from = page * PAGE_SIZE;
    const size = new Intl.NumberFormat(document.documentElement.lang || "en", {
      style: "unit", unit: "megabyte", maximumFractionDigits: 2,
    });
    status.textContent = inventory
      ? `${context.t("REGISTERED FILES")}: ${inventory.file_count} · ${size.format(inventory.bytes / 1_000_000)} · ${selected.size} / ${entries.length}`
      : "";
    previous.disabled = page === 0;
    next.disabled = from + PAGE_SIZE >= entries.length;
    empty.hidden = !inventory || entries.length > 0;
    rows.replaceChildren(...entries.slice(from, from + PAGE_SIZE).map((entry) => {
      const checkbox = el("input", { type: "checkbox" });
      checkbox.checked = selected.has(entry.id);
      checkbox.disabled = !entry.editable;
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) selected.add(entry.id);
        else selected.delete(entry.id);
        resetEditFields();
        clearReview();
        renderRows();
        rows.querySelector<HTMLInputElement>(`[data-row-id="${CSS.escape(entry.id)}"]`)?.focus({ preventScroll: true });
      });
      checkbox.dataset.rowId = entry.id;
      return el("li", {}, [
        el("label", {}, [checkbox, el("bdi", { text: entry.name })]),
        entry.available === false
          ? el("span", { className: "muted", label: "Not available" })
          : el("span", { className: "muted", text: size.format((entry.bytes ?? 0) / 1_000_000) }),
      ]);
    }));
    syncOptions();
    context.localize(rows);
  }

  function renderTrash(): void {
    trashRows.replaceChildren(...(inventory?.trash ?? []).map((item) => {
      const restore = actionButton("Restore", () => {
        if (!window.confirm(`${context.t("Restore")} · ${item.names.join(", ")}?`)) return;
        void context.guard(async () => {
          clearReview();
          const generation = profileGeneration;
          const person = context.person();
          const result = await context.client.execute<{ job: string }>("profile.files.restore", {
            person, operation: item.operation,
          });
          if (!currentProfile(person, generation)) return;
          restore.disabled = true;
          void refreshAfterJob(person, result.job);
          await context.showJob(result.job);
        });
      });
      restore.disabled = item.status !== "applied";
      return el("li", {}, [el("bdi", { text: item.names.join(", ") }), restore]);
    }));
    context.localize(trashRows);
  }

  async function load(preserve = false): Promise<void> {
    const person = context.person();
    const request = ++loadRequest;
    clearReview();
    const latest = await context.client.execute<Inventory>("profile.files", { person });
    if (request !== loadRequest || context.person() !== person) return;
    const prior = inventory?.entries.find((entry) => selected.size === 1 && selected.has(entry.id));
    clearReview();
    inventory = latest;
    if (preserve) retainSelection(matchingEntries());
    else {
      selected.clear();
      page = 0;
    }
    const remaining = latest.entries.find((entry) => selected.size === 1 && selected.has(entry.id));
    if (!remaining || prior?.id !== remaining.id || prior.name !== remaining.name ||
        prior.path !== remaining.path || prior.available !== remaining.available) resetEditFields();
    renderRows();
    renderTrash();
  }

  function currentProfile(person: string, generation: number): boolean {
    return profileGeneration === generation && context.person() === person;
  }

  async function refreshAfterJob(person: string, job: string): Promise<void> {
    const generation = profileGeneration;
    const active = () => currentProfile(person, generation);
    try {
      for (let attempt = 0; attempt < 20 && active(); attempt += 1) {
        if (attempt > 0) await new Promise((resolve) => setTimeout(resolve, 750));
        if (!active()) return;
        const result = await context.client.execute<{ status?: { status?: string } }>("job.read", { person, job });
        if (/^(complete|failed|cancelled)$/i.test(result.status?.status ?? "")) {
          if (active()) await load(true);
          return;
        }
      }
    } catch {
      // The job view and manual inventory refresh still work if polling fails.
    }
  }

  async function requestPreview(): Promise<void> {
    clearReview();
    const requested = revision;
    const person = context.person();
    const mode = action.value as FileAction;
    const plan = await context.client.execute<Plan>("profile.files.preview", {
      person, action: mode, ids: [...selected],
      ...(mode === "rename" ? { name: name.value.trim() } : {}),
      ...(mode === "replace" ? { replacement: replacement.value.trim(), storage_mode: replacementMode.value } : {}),
    });
    if (requested !== revision || context.person() !== person) return;
    activePlan = plan;
    const confirmation = el("input", { type: "checkbox" });
    const apply = actionButton("Apply reviewed changes", () => {
      if (!confirmation.checked || activePlan !== plan || context.person() !== person) return;
      void context.guard(async () => {
        const generation = profileGeneration;
        clearReview();
        const result = await context.client.execute<{ job: string }>("profile.files.apply", { person, token: plan.token });
        if (!currentProfile(person, generation)) return;
        selected.clear();
        resetEditFields();
        renderRows();
        void refreshAfterJob(person, result.job);
        await context.showJob(result.job);
      });
    });
    apply.disabled = true;
    confirmation.addEventListener("change", () => { apply.disabled = !confirmation.checked; });
    review.append(
      el("h3", { label: "Review changes" }),
      el("ul", { className: "report-list file-list" }, plan.entries.map((entry) => el("li", {}, [
        el("bdi", { text: entry.name }), el("bdi", { className: "muted", text: entry.path }),
      ]))),
      ...plan.warnings.map((warning) => el("p", { label: warning })),
    );
    if (plan.name) review.append(el("p", {}, [el("span", { label: "New name: " }), el("bdi", { text: plan.name })]));
    if (plan.replacement) review.append(
      el("p", {}, [el("span", { label: "Replacement file: " }), el("bdi", { text: plan.replacement })]),
      el("p", { label: plan.storage_mode === "move" ? "Move the replacement file after verification." : "Copy the replacement file; retain its original." }),
    );
    review.append(el("label", {}, [confirmation, el("span", { label: "I confirm these exact entries and changes." })]), apply);
    context.localize(review);
    review.scrollIntoView({ block: "nearest" });
  }

  search.addEventListener("input", () => {
    page = 0;
    const count = selected.size;
    retainSelection(matchingEntries());
    if (selected.size !== count) {
      resetEditFields();
      clearReview();
    }
    renderRows();
  });
  for (const input of [action, name, replacement, replacementMode]) {
    input.addEventListener("input", () => { clearReview(); syncOptions(); });
  }
  renderRows();
  return {
    panel, fields, load,
    refreshLabels: renderRows,
    reset() {
      profileGeneration += 1;
      loadRequest += 1;
      inventory = undefined;
      selected.clear();
      page = 0;
      name.value = "";
      replacement.value = "";
      search.value = "";
      replacementMode.value = "copy";
      action.value = "rename";
      clearReview();
      renderRows();
      renderTrash();
    },
  };
}
