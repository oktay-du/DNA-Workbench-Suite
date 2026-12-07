import { el } from "./dom";
import { actionButton, labeledInput, profilePanel, type PanelContext } from "./profile-panels";

type Evidence = {
  provider: string; model: string; version: string; data_date?: string; source_note?: string;
  comparability?: Record<string, unknown>; quality?: Record<string, unknown>; source_root_sha256?: string;
  regions?: Array<{ name: string; percent: number }>;
  traits?: Record<string, { probabilities: Record<string, number>; evidence?: string }>;
};
type Reading = { results: Array<{ id: string; person: string; data: Evidence }> };
const MAX_IMPORT = 2 * 1024 * 1024;
const objectRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value && typeof value === "object" && !Array.isArray(value));

export function ancestryPanel(context: PanelContext) {
  const { panel, fields } = profilePanel("Ancestry & traits");
  const records = el("select", { "aria-label": "Reports & documents" });
  const sections = el("div");
  const file = el("input", { type: "file", accept: ".json,application/json" });
  const confirm = el("input", { type: "checkbox" });
  const review = el("p", { role: "status", className: "muted" });
  const importPanel = el("details", {}, [el("summary", { label: "Import" })]);
  let reports: Reading["results"] = [];
  let candidate: Evidence | undefined;
  let owner = "";
  let fileRevision = 0;
  let readRevision = 0;

  const refresh = actionButton("Refresh view", () => void context.guard(load));
  const submit = actionButton("Import", () => void context.guard(async () => {
    if (!candidate || !confirm.checked || owner !== context.person()) return;
    const evidence = candidate;
    const person = owner;
    const revision = fileRevision;
    confirm.checked = false;
    syncImport();
    const imported = await context.client.execute<{ id: string }>("visual.import", { ...evidence, person });
    if (revision !== fileRevision || person !== context.person()) return;
    file.value = "";
    clearImport();
    await load(imported.id);
  }));
  const inspectFile = actionButton("Review changes", () => void context.guard(async () => {
    const input = file.files?.[0];
    if (!input) return;
    clearImport();
    const person = context.person();
    const revision = fileRevision;
    if (input.size > MAX_IMPORT) throw new Error(context.t("File too large."));
    let parsed: Evidence;
    try {
      parsed = JSON.parse(await input.text()) as Evidence;
    } catch {
      throw new Error("Invalid JSON");
    }
    if (revision !== fileRevision || person !== context.person()) return;
    if (!objectRecord(parsed) ||
        ![parsed.provider, parsed.model, parsed.version].every((value) => typeof value === "string" && value.trim())) {
      throw new Error(context.t("Specify source, model and version / data status; expressly mark unknown information as unknown."));
    }
    const { provider, model, version, data_date, source_note, regions, traits, comparability, quality, source_root_sha256 } = parsed;
    if ((regions !== undefined && (!Array.isArray(regions) || !regions.every(objectRecord))) ||
        [traits, comparability, quality].some((item) => item !== undefined && !objectRecord(item)) ||
        [data_date, source_note, source_root_sha256].some((item) => item !== undefined && typeof item !== "string")) {
      throw new Error("Invalid file format.");
    }
    if (!regions?.length && (!traits || !Object.keys(traits).length)) {
      throw new Error("No source or characteristic data are included.");
    }
    candidate = { provider, model, version, data_date, source_note, regions, traits, comparability, quality, source_root_sha256 };
    owner = person;
    review.textContent = [provider, model, version, source_note].filter(Boolean).join(" · ");
    syncImport();
  }));
  importPanel.append(labeledInput("Select the file ...", file), inspectFile, review,
    labeledInput("I confirm these exact entries and changes.", confirm), submit);
  fields.append(refresh, records, sections, importPanel);

  function syncImport(): void {
    inspectFile.disabled = !file.files?.length;
    confirm.disabled = !candidate;
    submit.disabled = !candidate || !confirm.checked;
  }
  function clearImport(): void {
    fileRevision += 1;
    candidate = undefined;
    confirm.checked = false;
    review.textContent = "";
    syncImport();
  }
  function render(): void {
    const data = reports.find((report) => report.id === records.value)?.data;
    sections.replaceChildren();
    if (!data) return;
    const percent = new Intl.NumberFormat(document.documentElement.lang || "en", {
      style: "percent", maximumFractionDigits: 2,
    });
    const regions = el("ul", { className: "report-list" }, (data.regions ?? []).map((region) => el("li", {}, [
      el("bdi", { text: region.name }), el("span", { text: percent.format(region.percent / 100) }),
    ])));
    sections.append(el("p", { className: "muted", text: data.source_note ?? "" }), regions);
    for (const [name, trait] of Object.entries(data.traits ?? {})) {
      sections.append(el("h3", { label: name }), el("ul", { className: "report-list" },
        Object.entries(trait.probabilities ?? {}).map(([label, probability]) => el("li", {}, [
          el("span", { label }), el("span", { text: percent.format(probability) }),
        ]))), el("p", { className: "muted", text: trait.evidence ?? "" }));
    }
    context.localize(sections);
  }
  async function load(preferred = records.value): Promise<void> {
    const person = context.person();
    const revision = ++readRevision;
    const result = await context.client.execute<Reading>("visual.read", { person });
    if (revision !== readRevision || person !== context.person()) return;
    reports = result.results.filter((report) => report.person === person);
    records.replaceChildren(...reports.map(({ id, data }) => el("option", {
      value: id, text: [data.provider, data.model, data.version, data.data_date].filter(Boolean).join(" · "),
    })));
    if (!reports.length) records.append(el("option", { label: "No completed result yet.", value: "" }));
    if (reports.some((report) => report.id === preferred)) records.value = preferred;
    context.localize(records);
    render();
  }
  file.addEventListener("change", clearImport);
  records.addEventListener("change", render);
  confirm.addEventListener("change", syncImport);
  syncImport();
  return {
    panel, fields, load, refreshLabels: render,
    reset() {
      readRevision += 1;
      reports = [];
      owner = "";
      records.replaceChildren();
      file.value = "";
      clearImport();
      render();
    },
  };
}
