import { el } from "./dom";
import { actionButton, labeledInput, profilePanel, statusLine, type PanelContext } from "./profile-panels";

type BatchItem = {
  id: string; name: string; person: string; provider: string; selected?: boolean;
  sha256?: string; color?: string; kind?: string; registered_id?: string;
  build?: string; issues?: string[];
  details?: { technical_color?: string };
};
type BatchProgress = { job: string; phase: string; total: number; done: number; notice?: string; error?: string };
type Batch = BatchProgress & { items: BatchItem[] };
type Choice = { id: string; person: string; provider: string; declared_build: string };
const PAGE_SIZE = 30;
const ACCEPT_PHASES = new Set(["review", "completed", "needs_attention"]);
const ACTIVE_PHASES = new Set(["scanning", "processing"]);

export function intakePanel(context: PanelContext, providers: () => string[]) {
  const { panel, fields } = profilePanel("Batch file preparation");
  const paths = el("textarea", { rows: "3", spellcheck: "false" });
  const include = el("input", { type: "checkbox" });
  const selectedJob = el("select", { "aria-label": "Job" });
  const choices = el("div", { className: "workflow-inputs intake-rows" });
  const progress = statusLine();
  const confirm = el("input", { type: "checkbox" });
  const followTools = el("input", { type: "checkbox" });
  const storage = el("select", {}, [
    el("option", { value: "copy", label: "Copy" }), el("option", { value: "move", label: "Move" }),
  ]);
  let batch: Batch | undefined;
  let page = 0;
  let readVersion = 0;
  let pollTimer: ReturnType<typeof setTimeout> | undefined;
  const selected = new Set<string>();
  const drafts = new Map<string, Choice>();
  const requestedPaths = () => [...new Set(paths.value.split(/\r?\n/).map((path) => path.trim()).filter(Boolean))];
  const checkedItem = (item: BatchItem) => Boolean(item.sha256) && !["red", "black"].includes(item.color ?? "");

  function addPaths(newPaths: string[]): void {
    paths.value = [...new Set([...requestedPaths(), ...newPaths])].join("\n");
    sync();
  }

  const pick = (directory: boolean) => void context.guard(async () => {
    const choice = await context.pick(directory, !directory);
    if (choice) addPaths(Array.isArray(choice) ? choice : [choice]);
  });
  const files = actionButton("Choose files", () => pick(false));
  const folder = actionButton("Choose folder and subfolders", () => pick(true));
  files.hidden = folder.hidden = !context.client.usesDesktopBridge;
  const start = actionButton("Check files", () => void context.guard(async () => {
    const requested = requestedPaths();
    if (!requested.length && !include.checked) throw new Error("Choose files or complete folders");
    const result = await context.client.execute<{ job: string }>("intake.start", {
      person: context.person(), files: requested, include_registered: include.checked,
    });
    await load(result.job, true);
  }));
  const refresh = actionButton("Refresh status", () => void context.guard(() => load(selectedJob.value)));
  const previous = actionButton("Back", () => { page -= 1; render(); });
  const next = actionButton("Continue", () => { page += 1; render(); });
  const cancel = actionButton("Request cancellation", () => {
    if (!batch || !window.confirm(context.t("Request cancellation"))) return;
    void context.guard(async () => {
      await context.client.execute("intake.cancel", { person: context.person(), job: selectedJob.value });
      await load(selectedJob.value);
    });
  });
  const accept = actionButton("Import checked files into the correct profiles", () => void context.guard(async () => {
    if (!batch || !confirm.checked || !ACCEPT_PHASES.has(batch.phase) || !selected.size) return;
    const job = batch.job;
    confirm.checked = false;
    await context.client.execute("intake.accept", {
      person: context.person(), job, items: [...drafts.values()].filter((draft) => selected.has(draft.id)), storage_mode: storage.value,
      confirmed: true, follow_tools: followTools.checked,
    });
    selected.clear();
    drafts.clear();
    await load(job);
  }));
  fields.append(
    labeledInput("Choose files or complete folders", paths), el("div", { className: "actions" }, [files, folder]),
    labeledInput("Also check all sources already imported into this profile", include), start,
    labeledInput("Job", selectedJob), el("div", { className: "actions" }, [refresh, cancel]), progress, choices,
    el("div", { className: "actions" }, [previous, next]),
    labeledInput("Storage mode", storage), labeledInput("Then run compatible tools sequentially", followTools),
    labeledInput("I checked the profile/provider assignments and approve importing these files.", confirm), accept,
  );

  function sync(): void {
    const canImport = Boolean(batch && ACCEPT_PHASES.has(batch.phase) && selected.size);
    confirm.disabled = !canImport;
    accept.disabled = !canImport || !confirm.checked;
    cancel.disabled = !batch || !ACTIVE_PHASES.has(batch.phase);
    start.disabled = (!requestedPaths().length && !include.checked) || Boolean(batch && ACTIVE_PHASES.has(batch.phase));
  }
  function changed(): void {
    confirm.checked = false;
    sync();
  }
  function render(): void {
    const currentItems = batch?.items ?? [];
    page = Math.min(page, Math.max(0, Math.ceil(currentItems.length / PAGE_SIZE) - 1));
    previous.disabled = page === 0;
    next.disabled = (page + 1) * PAGE_SIZE >= currentItems.length;
    progress.textContent = batch
      ? [`${context.t(batch.phase)} · ${batch.done}/${batch.total} · ${selected.size}`,
        batch.notice, batch.error].filter(Boolean).map((part) => context.t(part!)).join(" · ")
      : "";
    choices.replaceChildren(...currentItems.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map((item) => {
      const enable = Boolean(batch && ACCEPT_PHASES.has(batch.phase) && checkedItem(item));
      const draft = drafts.get(item.id);
      const includeItem = el("input", { type: "checkbox" });
      includeItem.checked = selected.has(item.id);
      includeItem.disabled = !enable;
      const rowId = "intake-file-" + encodeURIComponent(item.id);
      const destination = el("select", { id: rowId + "-destination", "aria-describedby": rowId }, context.people().map((person) =>
        el("option", { value: person.id, text: person.label ?? person.name ?? person.id })));
      destination.value = item.person;
      const technicalColor = item.details?.technical_color ?? item.color;
      destination.disabled = batch?.phase !== "review" || Boolean(item.registered_id) ||
        !item.sha256 || !technicalColor || ["red", "black"].includes(technicalColor);
      destination.addEventListener("change", () => {
        const newPerson = destination.value;
        destination.value = item.person;
        if (!batch || !newPerson) return;
        changed();
        void context.guard(async () => {
          const result = await context.client.execute<{ item: BatchItem }>("intake.assign", {
            person: context.person(), job: batch!.job, item: item.id, destination: newPerson,
          });
          Object.assign(item, result.item);
          if (checkedItem(item) && draft) draft.person = item.person;
          else if (!checkedItem(item)) { selected.delete(item.id); drafts.delete(item.id); }
          render();
        }).then(() => {
          document.getElementById(destination.id)?.focus({ preventScroll: true });
        });
      });
      const provider = el("select", { "aria-describedby": rowId }, [...new Set([item.provider || "Unknown", ...providers()])]
        .map((value) => el("option", { value, label: value })));
      provider.value = draft?.provider || item.provider || "Unknown";
      const build = el("select", { "aria-describedby": rowId }, ["Unknown", "GRCh37", "GRCh38"].map((value) => el("option", { value, label: value })));
      const detected = ["GRCh37", "GRCh38"].includes(item.build ?? "") ? item.build : undefined;
      build.value = detected ?? draft?.declared_build ?? "Unknown";
      provider.disabled = !enable;
      build.disabled = !enable || Boolean(detected);
      function update() {
        drafts.set(item.id, {
          id: item.id, person: item.person, provider: provider.value, declared_build: build.value,
        });
        if (includeItem.checked) selected.add(item.id);
        else selected.delete(item.id);
        changed();
      }
      for (const control of [includeItem, provider, build]) control.addEventListener("change", update);
      return el("div", {}, [
        el("label", {}, [includeItem, el("bdi", { id: rowId, text: item.name })]),
        ...(item.issues ?? []).map((issue) => el("small", { label: issue })),
        labeledInput("Destination profile: ", destination), labeledInput("Provider", provider),
        labeledInput("Reference build", build),
      ]);
    }));
    sync();
    context.localize(panel);
  }
  function updateBatch(latest: Batch | undefined): void {
    const reviewedCount = selected.size;
    const phaseChanged = latest?.phase !== batch?.phase;
    if (latest?.job !== batch?.job || !latest || !ACCEPT_PHASES.has(latest.phase)) {
      selected.clear();
      drafts.clear();
      if (latest?.job !== batch?.job) page = 0;
    } else {
      const previousItems = new Map(batch?.items.map((item) => [item.id, item]));
      const eligible = new Set(latest.items.filter((item) => {
        const previous = previousItems.get(item.id);
        return checkedItem(item) && item.sha256 === previous?.sha256 &&
          item.person === previous?.person && item.build === previous?.build &&
          item.registered_id === previous?.registered_id && item.provider === previous?.provider &&
          item.color === previous?.color && JSON.stringify(item.issues) === JSON.stringify(previous?.issues);
      }).map((item) => item.id));
      for (const id of drafts.keys()) {
        if (!eligible.has(id)) { drafts.delete(id); selected.delete(id); }
      }
    }
    batch = latest;
    if (phaseChanged || selected.size !== reviewedCount) confirm.checked = false;
    render();
  }

  function queuePoll(person: string, job: string, version: number, delay = 700): void {
    if (!batch || !ACTIVE_PHASES.has(batch.phase)) return;
    pollTimer = setTimeout(async () => {
      if (version !== readVersion || !panel.open || context.person() !== person) return;
      const idleDelay = Math.min(delay * 2, 4000);
      try {
        const progress = await context.client.execute<BatchProgress>("intake.read", { person, job, progress_only: true })
          .catch(() => undefined);
        if (version !== readVersion || !panel.open || context.person() !== person) return;
        if (batch && progress && progress.phase === batch.phase && progress.done === batch.done &&
          progress.total === batch.total && progress.notice === batch.notice && progress.error === batch.error) {
          queuePoll(person, job, version, idleDelay);
          return;
        }
        const latest = await context.client.execute<Batch>("intake.read", { person, job });
        if (version !== readVersion || !panel.open || context.person() !== person) return;
        updateBatch(latest);
        queuePoll(person, job, version);
      } catch {
        if (version === readVersion && panel.open && context.person() === person) queuePoll(person, job, version, idleDelay);
      }
    }, delay);
  }

  async function load(preferred = selectedJob.value, justStarted = false): Promise<void> {
    const person = context.person();
    if (!person) return;
    clearTimeout(pollTimer);
    const version = ++readVersion;
    const history = await context.client.execute<{ jobs: BatchProgress[] }>("intake.list", { person });
    if (version !== readVersion || context.person() !== person) return;
    const job = justStarted ? preferred : history.jobs.find((entry) => entry.job === preferred)?.job ?? history.jobs[0]?.job ?? "";
    const latest = job ? await context.client.execute<Batch>("intake.read", { person, job }) : undefined;
    if (version !== readVersion || context.person() !== person) return;
    const ids = new Set(history.jobs.map((entry) => entry.job));
    if (job) ids.add(job);
    selectedJob.replaceChildren(...(job ? Array.from(ids, (id) => el("option", { value: id, text: id }))
      : [el("option", { value: "", label: "No jobs available yet." })]));
    selectedJob.value = job;
    updateBatch(latest);
    if (job) queuePoll(person, job, version);
  }
  selectedJob.addEventListener("change", () => void context.guard(() => load(selectedJob.value)));
  storage.addEventListener("change", changed);
  followTools.addEventListener("change", changed);
  confirm.addEventListener("change", sync);
  paths.addEventListener("input", sync);
  include.addEventListener("change", sync);
  render();
  return {
    panel, fields, load, addPaths, focusPaths: () => paths.focus(), refreshLabels: render,
    reset() {
      clearTimeout(pollTimer);
      readVersion += 1;
      batch = undefined;
      paths.value = "";
      include.checked = false;
      followTools.checked = false;
      confirm.checked = false;
      selectedJob.replaceChildren();
      selected.clear();
      drafts.clear();
      storage.value = "copy";
      page = 0;
      render();
    },
  };
}
