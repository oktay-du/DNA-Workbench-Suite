import {
  SuiteClient,
  type AskResult,
  type ReportMetadata,
  type StreamEvent,
} from "./api";
import { el, localize } from "./dom";
import { ancestryPanel } from "./ancestry-panel";
import { familyMessages } from "./family-locales";
import { familyPanel } from "./family-panel";
import { intakePanel } from "./intake-panel";
import { profileBackup } from "./profile-backup";
import { profileDetails } from "./profile-details";
import { profileFiles } from "./profile-files";
import type { PanelContext, ProfilePerson } from "./profile-panels";
import { previewMessages } from "./preview-locales";
import { updatePanel } from "./update-panel";
import { workflowPanel, type Workflow } from "./workflows";

type Person = ProfilePerson;
type MemoryEntry = { id: string; kind: "note" | "exchange"; text: string; job: string };
type JobRow = { job: string; task?: string; status?: string };
const isMultiQcReport = (name: string): boolean => /(?:^|\/)multiqc_report\.html$/i.test(name);
const isHtmlReport = (name: string): boolean =>
  isMultiQcReport(name) || /^(?:pgs\/[^/]+\/score\/report|pharmcat\/[^/]+\.report)\.html$/i.test(name);
type Presentation = {
  settings: { language: string; theme: string; design?: string };
  languages: Array<{ id: string; name: string; flag: string; dir?: string }>;
  messages: Record<string, string>;
};
const classicLabels: Record<string, string> = {
  workflows: "Workflows", dashboard: "Overview", profile: "My profile",
  intake: "Batch file preparation", "file-manager": "Profile file manager", sources: "Files & profiles",
  quality: "Quality checks", variants: "Genome & variants", sequences: "Sequence lab", family: "Family tree",
  matching: "DNA comparisons", ancestry: "Ancestry & traits", health: "Health research",
  findings: "Findings & local tests", reports: "Reports & export", artwork: "Image assistant & atlas",
  creative: "Storybook & creative", jobs: "Jobs", samples: "Sample data", versions: "Versions & data",
  tools: "Tool library", genocat: "GenoCAT & tool gallery", plugins: "Plugins & sources",
  "optional-assets": "Guided optional imports", ai: "AI assistant", agents: "Agents & CLI",
  donations: "Donations", feedback: "Feedback & bugs", notices: "About & privacy", settings: "Settings",
  import: "Batch file preparation",
};

export function mountApp(root: HTMLElement, client: SuiteClient): void {
  root.replaceChildren();
  let people: Person[] = [];
  let providers: string[] = [];
  let presentation: Presentation | undefined;
  const shell = el("div", { className: "app" });
  const brand = el("div", { className: "brand-row" }, [
    el("h1", { className: "brand" }, [
      "DNA Workbench",
      el("small", { label: "Your workspace" }),
    ]),
  ]);

  const sidebar = el("section", { className: "panel" });
  const main = el("section", { className: "panel" });
  const layout = el("div", { className: "layout" }, [sidebar, main]);
  const error = el("p", { className: "error", role: "alert" });
  const appearance = el("details", {}, [el("summary", { label: "Appearance" })]);
  const languageSelect = el("select", { "aria-label": "Language" });
  const themeSelect = el("select", { "aria-label": "Appearance" }, ["system", "light", "dark"].map((theme) => el("option", {
    value: theme, label: {system: "System theme", light: "Light theme", dark: "Dark theme"}[theme]!,
  })));
  appearance.append(languageSelect, themeSelect);
  sidebar.append(appearance);

  sidebar.append(
    el("h2", { label: "Profile" }),
    el("label", { for: "person", label: "Active profile" }),
  );
  const personSelect = el("select", { id: "person", "aria-label": "Profiles" });
  sidebar.append(personSelect);
  const createProfile = el("details", {}, [el("summary", { label: "Create profile" })]);
  const createForm = el("form");
  const profileName = el("input", { "aria-label": "Profile name:", required: "", maxlength: "160" });
  const createProfileButton = el("button", { type: "submit", label: "Create profile" });
  createForm.append(profileName, createProfileButton);
  createProfile.append(createForm);
  sidebar.append(createProfile);
  const loadMeta = el("button", { type: "button", className: "secondary", label: "Refresh view" });
  const searchBtn = el("button", { type: "button", className: "secondary", label: "Search evidence" });
  const askBtn = el("button", { type: "button", label: "Ask with sources" });
  const streamBtn = el("button", { type: "button", className: "secondary", label: "Send to local AI" });
  const pickFolderBtn = el("button", {
    type: "button",
    className: "secondary",
    label: "Choose folder and subfolders",
  });
  const pickFilesBtn = el("button", {
    type: "button",
    className: "secondary",
    label: "Choose files",
  });
  const inspectFilesBtn = el("button", {
    type: "button",
    label: "Check files",
    disabled: "",
  });
  const clearPickedFilesBtn = el("button", { type: "button", className: "secondary", label: "Clear selection" });
  for (const button of [pickFolderBtn, pickFilesBtn, inspectFilesBtn, clearPickedFilesBtn]) {
    button.hidden = !client.usesDesktopBridge;
  }
  const sampleCreateBtn = el("button", {
    type: "button",
    className: "secondary",
    label: "Load sample profiles",
  });
  const aiStatusBtn = el("button", {
    type: "button",
    className: "secondary",
    label: "Local AI status",
  });
  const aiStopBtn = el("button", {
    type: "button",
    className: "secondary",
    label: "Unload model",
  });
  const aiFeedback = el("pre", { className: "job-output muted", role: "status", hidden: "" });
  const reconnect = el("button", { type: "button", label: "Reconnect", hidden: "" });
  const pickedPaths = el("p", { className: "muted", id: "picked-paths", role: "status" });
  const classicPanel = el("details", {}, [el("summary", { label: "Classic workspace" })]);
  const classicRoute = el("select", { "aria-label": "Classic workspace" });
  const openClassic = el("button", { type: "button", label: "Open with active profile", disabled: "" });
  const classicFeedback = el("p", { className: "muted", role: "status" });
  classicPanel.append(classicRoute, openClassic, classicFeedback);
  const searchBox = el("input", {
    id: "search-query",
    type: "search",
    "aria-label": "Search evidence",
    placeholder: "Search",
  }) as HTMLInputElement;
  const question = el("textarea", {
    id: "question",
    "aria-label": "Question",
    placeholder: "Question",
  }) as HTMLTextAreaElement;
  const memoryPanel = el("details", {}, [el("summary", { label: "Saved AI context" })]);
  const memoryFields = el("fieldset");
  const memoryList = el("select", { "aria-label": "Saved AI context" });
  const memoryText = el("textarea", { "aria-label": "Note", maxlength: "4000" });
  const useMemory = el("input", { type: "checkbox" });
  const newNote = el("button", { type: "button", label: "New note" });
  const saveNote = el("button", { type: "button", label: "Save" });
  const saveExchange = el("button", { type: "button", label: "Save last exchange", disabled: "" });
  const removeMemory = el("button", { type: "button", label: "Delete", disabled: "" });
  memoryFields.append(memoryList, memoryText, el("label", {}, [useMemory, el("span", { label: "Use in the next local model answer" })]),
    el("div", { className: "actions" }, [newNote, saveNote, saveExchange, removeMemory]));
  memoryPanel.append(memoryFields);
  sidebar.append(
    el("label", { for: "search-query", label: "Search evidence" }),
    searchBox,
    el("label", { for: "question", label: "Question" }),
    question,
    el("div", { className: "actions" }, [loadMeta, searchBtn, askBtn, streamBtn]),
    el("div", { className: "actions" }, [sampleCreateBtn, aiStatusBtn, aiStopBtn]),
    aiFeedback, reconnect,
    memoryPanel,
    classicPanel,
    el("div", { className: "actions" }, [pickFolderBtn, pickFilesBtn, clearPickedFilesBtn, inspectFilesBtn]),
    pickedPaths,
  );

  main.append(el("h2", { label: "Reports & documents" }));
  const metaBox = el("div", { className: "meta" });
  const reportList = el("ul", { className: "report-list" });
  const answerTitle = el("h2", { label: "Answer" });
  const answer = el("p", { className: "answer" });
  const sources = el("ol", { className: "sources" });
  const jobsPanel = el("details", {}, [el("summary", { label: "Jobs" })]);
  const jobFields = el("fieldset");
  const jobChoices = el("select", { "aria-label": "Jobs" }, [
    el("option", { value: "", label: "No jobs available yet." }),
  ]);
  const jobRefresh = el("button", { type: "button", label: "Refresh status" });
  const jobInspect = el("button", { type: "button", label: "Result / log", disabled: "" });
  const jobCancel = el("button", { type: "button", label: "Request cancellation", disabled: "" });
  const resultChoices = el("select", { "aria-label": "Saved results" });
  const resultRead = el("button", { type: "button", label: "View saved result", disabled: "" });
  const resultTools = el("div", { hidden: "" }, [resultChoices, resultRead]);
  const jobOutput = el("pre", { className: "job-output", "aria-live": "polite" });
  const jobFeedback = el("p", { className: "muted", role: "status" });
  const reportOutput = el("div");
  jobFields.append(jobChoices, el("div", { className: "actions" }, [jobRefresh, jobInspect, jobCancel]), jobFeedback, jobOutput, resultTools, reportOutput);
  jobsPanel.append(jobFields);
  const workflows = workflowPanel({
    client,
    person: selectedPerson,
    guard: withGuard,
    translate: t,
    localize: applyLabels,
    pick: pickLocalPath,
    openClassic: openSpecial,
    showJob,
  });
  const panelContext: PanelContext = {
    client, person: selectedPerson, people: () => people, guard: withGuard, t, localize: applyLabels,
    profilesChanged: async (preferred) => {
      const changed = await refreshPeople(preferred ?? selectedPerson());
      if (preferred && !changed) clearProfileContext();
      if (preferred || changed) await loadProfileContext();
    },
    showJob,
    openWorkflow: workflows.open,
    pick: pickLocalPath,
  };
  const files = profileFiles(panelContext);
  const details = profileDetails(panelContext);
  const family = familyPanel(panelContext);
  const ancestry = ancestryPanel(panelContext);
  const intake = intakePanel(panelContext, () => providers);
  const backup = profileBackup(panelContext);
  const updates = updatePanel(panelContext);
  sidebar.append(updates.panel);
  const specialPanels = [intake, files, details, family, ancestry, backup];
  const openedWithAction = new WeakSet<HTMLDetailsElement>();
  main.append(workflows.panel, ...specialPanels.map((section) => section.panel),
    metaBox, reportList, answerTitle, answer, sources, jobsPanel, error);

  shell.append(brand, layout);
  root.append(shell);

  let actionBusy = false;
  let stopBusy = false;
  let streamGeneration = 0;
  let streaming = false;
  let saved: MemoryEntry[] = [];
  let lastExchange = "";
  let jobs: JobRow[] = [];
  const cancellationRequested = new Set<string>();
  let pickedFiles: string[] = [];
  let inspectionJob = "";
  let selectionLimitExceeded = false;
  let classicRoutes: string[] = [];
  const pendingPanels = new Map<HTMLDetailsElement, () => Promise<void>>();
  function t(label: string): string {
    return presentation?.messages[label] ?? label;
  }

  function applyLabels(element: HTMLElement = root): void {
    localize(element, presentation?.messages ?? {});
  }
  const systemDark = window.matchMedia("(prefers-color-scheme: dark)");
  function applyTheme(): void {
    const theme = presentation?.settings.theme ?? "system";
    document.documentElement.dataset.theme = theme === "system" ? (systemDark.matches ? "dark" : "light") : theme;
  }
  systemDark.addEventListener("change", applyTheme);
  applyTheme();

  function selectedPerson(): string {
    return personSelect.value;
  }

  function syncReportControls(): void {
    const canUseProfile = !actionBusy && !stopBusy && Boolean(selectedPerson());
    loadMeta.disabled = !canUseProfile;
    searchBtn.disabled = !canUseProfile || !searchBox.value.trim();
    askBtn.disabled = !canUseProfile || !question.value.trim();
    streamBtn.disabled = askBtn.disabled;
  }

  function syncControls(): void {
    const busy = actionBusy || stopBusy;
    syncReportControls();
    reconnect.disabled = busy;
    sampleCreateBtn.disabled = busy;
    aiStatusBtn.disabled = busy;
    const canPick = !busy && Boolean(selectedPerson());
    pickFolderBtn.disabled = !canPick;
    pickFilesBtn.disabled = !canPick;
    clearPickedFilesBtn.disabled = !canPick || pickedFiles.length === 0;
    inspectFilesBtn.disabled = !canPick || pickedFiles.length === 0;
    personSelect.disabled = busy;
    profileName.disabled = busy;
    createProfileButton.disabled = busy;
    languageSelect.disabled = busy || !presentation;
    themeSelect.disabled = busy || !presentation;
    classicRoute.disabled = busy;
    openClassic.disabled = busy || !classicRoutes.includes(classicRoute.value);
    memoryFields.disabled = busy || !selectedPerson();
    jobFields.disabled = busy || !selectedPerson();
    for (const section of specialPanels) {
      section.fields.disabled = busy || (section !== backup && !selectedPerson());
    }
    workflows.disable(busy || !selectedPerson());
    updates.disable(busy);
    // Stop stays available during a guarded action so it can interrupt a stream,
    // but not while another stop request is already in flight.
    aiStopBtn.disabled = stopBusy;
  }

  function setBusy(busy: boolean): void {
    actionBusy = busy;
    syncControls();
    if (!busy) queueMicrotask(loadPendingPanel);
  }

  searchBox.addEventListener("input", syncReportControls);
  question.addEventListener("input", syncReportControls);

  function loadPendingPanel(): void {
    if (actionBusy || stopBusy) return;
    const next = pendingPanels.entries().next();
    if (next.done) return;
    const [panel, load] = next.value;
    pendingPanels.delete(panel);
    if (panel.open) void withGuard(load);
    else queueMicrotask(loadPendingPanel);
  }

  function loadOnOpen(panel: HTMLDetailsElement, load: () => Promise<void>, ready = () => Boolean(selectedPerson())): void {
    panel.addEventListener("toggle", () => {
      if (openedWithAction.delete(panel)) return;
      if (panel.open && ready()) pendingPanels.set(panel, load);
      else pendingPanels.delete(panel);
      loadPendingPanel();
    });
  }

  for (const section of specialPanels) loadOnOpen(section.panel, section.load);

  async function refreshPeople(preferredId?: string): Promise<boolean> {
    const previous = selectedPerson();
    const listed = await client.execute<{ people: Person[]; providers?: string[]; catalog?: { tasks: Workflow[] } }>("workspace.snapshot");
    if (listed.catalog) workflows.setCatalog(listed.catalog.tasks);
    people = listed.people || [];
    providers = listed.providers ?? [];
    personSelect.replaceChildren();
    if (!people.length) {
      personSelect.append(el("option", { value: "", label: "Create a profile first." }));
      applyLabels(personSelect);
      if (previous) clearProfileContext();
      return Boolean(previous);
    }
    for (const person of people) {
      const label = person.label || person.name || person.id;
      personSelect.append(
        el("option", {
          value: person.id,
          text: label === person.id ? person.id : `${label} (${person.id})`,
        }),
      );
    }
    const preferred =
      people.find((row) => row.id === preferredId) ||
      people.find((row) => row.id === "DEMO_Alex") ||
      people.find((row) => /example/i.test(row.label || row.name || "")) ||
      people[0];
    personSelect.value = preferred.id;
    const changed = previous !== preferred.id;
    if (changed) clearProfileContext();
    return changed;
  }

  async function pickLocalPath(directory: boolean, multiple: boolean, title = "Choose a local path") {
    const { open } = await import("@tauri-apps/plugin-dialog");
    return open({
      directory,
      multiple,
      title: t(title),
    });
  }

  function renderPickedPaths(): void {
    const message = selectionLimitExceeded ? t("Select 1–50 files.") : "";
    const selection = pickedFiles.length ? `${t("File")} (${pickedFiles.length}): ${pickedFiles.join(", ")}` : "";
    const job = inspectionJob ? `${t("Start job")} · ${inspectionJob}` : "";
    pickedPaths.textContent = [message, selection, job].filter(Boolean).join(" · ");
  }

  function showError(message: string): void {
    error.textContent = t(message);
  }

  function renderReports(document: ReportMetadata): void {
    if (document.person !== selectedPerson()) return;
    metaBox.replaceChildren(
      el("div", {
        text: `person=${document.person} cache=${document.cache || "—"} backend=${document.backend || "—"}`,
      }),
      el("div", { text: `revision=${document.revision || "—"}` }),
    );
    reportList.replaceChildren();
    const reports = document.reports || [];
    if (!reports.length) {
      reportList.append(el("li", { className: "muted", label: "No completed result yet." }));
      applyLabels(reportList);
      return;
    }
    for (const report of reports) {
      reportList.append(
        el("li", {}, [
          el("strong", { text: String(report.job) }),
          el("span", { className: "muted", text: `${report.task} · ${report.completed || "completed"}` }),
        ]),
      );
    }
  }

  function renderSources(items: AskResult["sources"]): void {
    sources.replaceChildren();
    for (const item of items || []) {
      sources.append(
        el("li", {
          text: `${item.job} (${item.task}) · profile ${item.person}`,
        }),
      );
    }
  }

  let activeActions = 0;
  async function withGuard(fn: () => Promise<void>): Promise<void> {
    showError("");
    activeActions += 1;
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      showError(err instanceof Error ? err.message : String(err));
    } finally {
      activeActions -= 1;
      setBusy(activeActions > 0);
    }
  }

  async function loadPresentation(): Promise<void> {
    presentation = await client.execute<Presentation>("settings.presentation");
    const { settings, languages } = presentation;
    presentation.messages = { ...presentation.messages, ...previewMessages(settings.language), ...familyMessages(settings.language) };
    languageSelect.replaceChildren(...languages.map((language) => {
      const flag = String.fromCodePoint(...Array.from(language.flag.toUpperCase(), (letter) => 127397 + letter.charCodeAt(0)));
      return el("option", { value: language.id, text: `${flag} ${language.name}` });
    }));
    languageSelect.value = settings.language;
    themeSelect.value = settings.theme;
    document.documentElement.lang = settings.language;
    document.documentElement.dir = languages.find((language) => language.id === settings.language)?.dir ?? "ltr";
    renderPickedPaths();
    applyTheme();
    applyLabels();
    renderMemoryChoices();
    workflows.refreshLabels();
    files.refreshLabels();
    intake.refreshLabels();
    updates.refreshLabels();
    ancestry.refreshLabels();
    family.refreshLabels();
    for (const choice of jobChoices.options) {
      const row = jobs.find((job) => job.job === choice.value);
      if (row) choice.textContent = jobLabel(row);
    }
    syncControls();
  }

  function updatePresentation(): void {
    if (!presentation) return;
    const previous = presentation.settings;
    const requested = {
      language: languageSelect.value, theme: themeSelect.value, design: previous.design ?? "studio",
    };
    void withGuard(async () => {
      try {
        try {
          await client.execute("settings.update", requested);
        } catch (error) {
          if (!(error instanceof TypeError)) throw error;
          // A lost response can follow a successful write. Read the settings
          // back before reporting failure or asking the user to retry.
        }
        await loadPresentation();
        if (presentation?.settings.language !== requested.language ||
            presentation.settings.theme !== requested.theme) {
          throw new Error(t("Failed") + " · " + t("Appearance"));
        }
      } catch (error) {
        languageSelect.value = presentation?.settings.language ?? previous.language;
        themeSelect.value = presentation?.settings.theme ?? previous.theme;
        throw error;
      }
    });
  }
  languageSelect.addEventListener("change", updatePresentation);
  themeSelect.addEventListener("change", updatePresentation);

  loadOnOpen(classicPanel, loadClassicRoutes, () => !classicRoutes.length);
  async function loadClassicRoutes(): Promise<void> {
    const result = await client.execute<{ routes: string[] }>("ui.routes");
    classicRoutes = result.routes;
    classicRoute.replaceChildren(...classicRoutes.map((route) => el("option", {
      value: route, label: classicLabels[route] ?? route,
    })));
    applyLabels(classicRoute);
  }
  classicRoute.addEventListener("change", syncControls);
  async function navigateClassic(route: string): Promise<void> {
    if (!classicRoutes.length) await loadClassicRoutes();
    if (!classicRoutes.includes(route)) return;
    if (!client.usesDesktopBridge) {
      window.location.assign(`/app#${encodeURIComponent(route)}`);
      return;
    }
    const person = selectedPerson();
    await client.execute("ui.navigate", { route, ...(person ? { person } : {}) });
    classicFeedback.textContent = t("Open this view in the menu.");
  }
  async function openSpecial(route: string): Promise<void> {
    const section = { intake, profile: details, "file-manager": files, family, ancestry }[route as
      "intake" | "profile" | "file-manager" | "family" | "ancestry"];
    if (!section) return navigateClassic(route);
    if (!section.panel.open) {
      openedWithAction.add(section.panel);
      section.panel.open = true;
    }
    await section.load();
    section.panel.scrollIntoView({ block: "nearest" });
  }
  openClassic.addEventListener("click", () => withGuard(() => navigateClassic(classicRoute.value)));

  function syncJobSelection(reset = true): void {
    const row = jobs.find((job) => job.job === jobChoices.value);
    jobInspect.disabled = !row;
    jobCancel.disabled = !row || cancellationRequested.has(row.job) || !/^(running|queued|preparing)$/i.test(row.status ?? "");
    if (!reset) return;
    resultChoices.replaceChildren();
    reportOutput.replaceChildren();
    resultRead.disabled = true;
    resultTools.hidden = true;
    jobOutput.textContent = row ? jobSummary(row) : "";
    renderJobFeedback();
  }

  function renderJobFeedback(): void {
    jobFeedback.textContent = cancellationRequested.has(jobChoices.value)
      ? t("Request cancellation") + " · " + t("Refresh status")
      : "";
  }

  function jobSummary(row: JobRow): string {
    return `${row.task ?? row.job} · ${t(row.status ?? "—")}`;
  }

  function jobLabel(row: JobRow): string {
    return `${jobSummary(row)} (${row.job})`;
  }

  async function loadJobs(wanted = jobChoices.value): Promise<void> {
    const person = selectedPerson();
    const previous = jobChoices.value;
    const old = jobs.find((row) => row.job === previous);
    const onlySummary = old && jobOutput.textContent === jobSummary(old) && resultTools.hidden;
    const result = await client.execute<{ jobs: JobRow[] }>("job.list", { person });
    if (selectedPerson() !== person) return;
    jobs = result.jobs;
    for (const requested of cancellationRequested) {
      const row = jobs.find((job) => job.job === requested);
      if (!row || !/^(running|queued|preparing)$/i.test(row.status ?? "")) cancellationRequested.delete(requested);
    }
    jobChoices.replaceChildren(el("option", { value: "", label: jobs.length ? "Job" : "No jobs available yet." }),
      ...jobs.map((row) => el("option", { value: row.job, text: jobLabel(row) })));
    jobChoices.value = jobs.some((row) => row.job === wanted) ? wanted : "";
    syncJobSelection(!jobChoices.value || jobChoices.value !== previous || Boolean(onlySummary));
    renderJobFeedback();
    applyLabels(jobChoices);
  }

  async function showJob(job: string): Promise<void> {
    if (!jobsPanel.open) {
      openedWithAction.add(jobsPanel);
      jobsPanel.open = true;
    }
    pendingPanels.delete(jobsPanel);
    await loadJobs(job);
    jobsPanel.scrollIntoView({ block: "nearest" });
  }

  loadOnOpen(jobsPanel, loadJobs);
  jobChoices.addEventListener("change", () => syncJobSelection());
  resultChoices.addEventListener("change", () => {
    reportOutput.replaceChildren();
  });
  jobRefresh.addEventListener("click", () => withGuard(loadJobs));
  jobInspect.addEventListener("click", () => withGuard(async () => {
    const person = selectedPerson();
    const job = jobChoices.value;
    const file = resultChoices.value;
    const result = await client.execute<{ status?: { status?: string }; log?: string; errors?: string; artifacts?: Array<{ name: string }> }>("job.read", {
      person, job,
    });
    if (selectedPerson() !== person || jobChoices.value !== job) return;
    reportOutput.replaceChildren();
    const row = jobs.find((job) => job.job === jobChoices.value);
    if (row && result.status?.status) {
      row.status = result.status.status;
      if (!/^(running|queued|preparing)$/i.test(row.status)) cancellationRequested.delete(job);
      jobChoices.selectedOptions[0].textContent = jobLabel(row);
      syncJobSelection(false);
      renderJobFeedback();
    }
    jobOutput.textContent = [JSON.stringify(result.status, null, 2), result.log, result.errors].filter(Boolean).join("\n\n");
    const artifacts = new Set((result.artifacts ?? []).map(({ name }) => name)
      .filter((name) => isHtmlReport(name) || /\.(txt|json|csv|tsv|md)$/i.test(name)));
    if (jobChoices.value.startsWith("transfer_") && result.status?.status === "Complete") {
      artifacts.add("result.json");
    }
    resultChoices.replaceChildren(...Array.from(artifacts, (name) => el("option", { value: name, text: name })));
    if (artifacts.has(file)) resultChoices.value = file;
    resultTools.hidden = artifacts.size === 0;
    resultRead.disabled = resultTools.hidden;
    if (resultTools.hidden) {
      jobOutput.textContent = [jobOutput.textContent, t("No results yet.")].filter(Boolean).join("\n\n");
    }
  }));
  resultRead.addEventListener("click", () => withGuard(async () => {
    const person = selectedPerson();
    const job = jobChoices.value;
    const file = resultChoices.value;
    const html = isHtmlReport(file);
    reportOutput.replaceChildren();
    const result = await client.execute<{ text: string; truncated: boolean }>(html ? "result.preview" : "result.read_text", {
      person, job, file,
    });
    if (selectedPerson() !== person || jobChoices.value !== job || resultChoices.value !== file) return;
    const message = result.truncated
      ? t("Preview truncated; full file is in the result folder.")
      : !result.text.trim()
        ? t("No results yet.")
        : "";
    if (html && !message) {
      const frame = el("iframe", { title: file, className: "job-report", sandbox: "", referrerpolicy: "no-referrer" });
      const policy = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; form-action 'none'; base-uri 'none'";
      // MultiQC's script normally clears this indicator after initialization.
      const previewStyle = isMultiQcReport(file) ? "<style>.mqc_loading_warning { display: none !important; }</style>" : "";
      frame.srcdoc = `<!doctype html><meta http-equiv="Content-Security-Policy" content="${policy}">` + previewStyle + result.text;
      reportOutput.append(frame);
    }
    const text = [html ? "" : result.text, message].filter(Boolean).join("\n\n");
    if (text) reportOutput.append(el("pre", { className: "job-output", "aria-live": "polite", text }));
  }));
  jobCancel.addEventListener("click", () => {
    if (!window.confirm(t("Request cancellation"))) return;
    void withGuard(async () => {
      const job = jobChoices.value;
      const reply = await client.execute<{ status: string }>("job.cancel", { person: selectedPerson(), job });
      if (reply.status === "cancel-requested") cancellationRequested.add(job);
      else cancellationRequested.delete(job);
      syncJobSelection(false);
      renderJobFeedback();
      await loadJobs();
    });
  });

  function syncNote(): void {
    const existing = saved.find((entry) => entry.id === memoryList.value);
    const text = memoryText.value.trim();
    saveNote.disabled = !text || text === existing?.text;
  }

  function selectMemory(id = ""): void {
    memoryList.value = id;
    memoryText.value = saved.find((row) => row.id === id)?.text ?? "";
    removeMemory.disabled = !id;
    saveExchange.disabled = !lastExchange;
    syncNote();
  }

  function renderMemoryChoices(): void {
    const selected = memoryList.value;
    memoryList.replaceChildren(el("option", { value: "", label: "New note" }), ...saved.map((row) =>
      el("option", { value: row.id, text: `${t(row.kind === "exchange" ? "Unconfirmed exchange" : "Note")} · ${row.text.slice(0, 42)}` }),
    ));
    if (saved.some((row) => row.id === selected)) memoryList.value = selected;
    applyLabels(memoryList);
  }

  async function loadMemory(id?: string): Promise<void> {
    const selected = memoryList.value;
    const draft = memoryText.value;
    const dirty = draft !== (saved.find((entry) => entry.id === selected)?.text ?? "");
    const result = await client.execute<{ entries: MemoryEntry[] }>("ai.memory.list", { person: selectedPerson() });
    saved = result.entries;
    renderMemoryChoices();
    const available = (candidate: string) => saved.some((entry) => entry.id === candidate);
    selectMemory(id ?? (available(selected) ? selected : ""));
    if (id === undefined && dirty && (!selected || available(selected))) memoryText.value = draft;
    syncNote();
  }

  loadOnOpen(memoryPanel, loadMemory);
  memoryList.addEventListener("change", () => selectMemory(memoryList.value));
  memoryText.addEventListener("input", syncNote);
  newNote.addEventListener("click", () => selectMemory());
  saveNote.addEventListener("click", () => withGuard(async () => {
    if (saveNote.disabled) return;
    const selected = saved.find((row) => row.id === memoryList.value);
    const entry = await client.execute<{ id: string }>("ai.memory.save", {
      person: selectedPerson(), kind: selected?.kind ?? "note", text: memoryText.value,
      ...(selected ? { entry: selected.id, job: selected.job } : {}),
    });
    await loadMemory(entry.id);
  }));
  saveExchange.addEventListener("click", () => withGuard(async () => {
    if (!lastExchange) return;
    const entry = await client.execute<{ id: string }>("ai.memory.save", {
      person: selectedPerson(), kind: "exchange", text: lastExchange.slice(0, 4000),
    });
    await loadMemory(entry.id);
  }));
  removeMemory.addEventListener("click", () => {
    const entry = memoryList.value;
    if (!entry || !window.confirm(t("Delete selected entry?"))) return;
    void withGuard(async () => {
      await client.execute("ai.memory.delete", { person: selectedPerson(), entry });
      await loadMemory("");
    });
  });
  function clearProfileContext(): void {
    searchBox.value = "";
    question.value = "";
    lastExchange = "";
    useMemory.checked = false;
    saved = [];
    memoryList.replaceChildren();
    selectMemory();
    jobs = [];
    cancellationRequested.clear();
    workflows.reset();
    for (const section of specialPanels) section.reset();
    pickedFiles = [];
    inspectionJob = "";
    selectionLimitExceeded = false;
    renderPickedPaths();
    jobChoices.replaceChildren(el("option", { value: "", label: "No jobs available yet." }));
    applyLabels(jobChoices);
    syncJobSelection();
    answer.textContent = "";
    sources.replaceChildren();
    reportList.replaceChildren();
    metaBox.replaceChildren();
  }
  async function loadProfileContext(): Promise<void> {
    const person = selectedPerson();
    if (!person) return;
    const operations: Array<Promise<void>> = [
      client.reportMetadata(person).then(renderReports),
    ];
    if (memoryPanel.open) {
      pendingPanels.delete(memoryPanel);
      operations.push(loadMemory());
    }
    if (jobsPanel.open) {
      pendingPanels.delete(jobsPanel);
      operations.push(loadJobs());
    }
    for (const section of specialPanels) {
      if (!section.panel.open) continue;
      pendingPanels.delete(section.panel);
      operations.push(section.load());
    }
    const results = await Promise.allSettled(operations);
    const failed = results.find((result) => result.status === "rejected");
    if (failed?.status === "rejected") throw failed.reason;
  }
  personSelect.addEventListener("change", () => withGuard(async () => {
    clearProfileContext();
    await loadProfileContext();
  }));

  createForm.addEventListener("submit", (event) => {
    event.preventDefault();
    void withGuard(async () => {
      const label = profileName.value.trim();
      if (!label) throw new Error("Profile name:");
      const created = await client.execute<{ person: string }>("profile.create", { label });
      await refreshPeople(created.person);
      profileName.value = "";
      createProfile.open = false;
      await loadProfileContext();
    });
  });

  loadMeta.addEventListener("click", () =>
    withGuard(async () => {
      const person = selectedPerson();
      const document = await client.reportMetadata(person);
      if (person !== selectedPerson()) return;
      renderReports(document);
      answer.textContent = "";
      sources.replaceChildren();
    }),
  );

  searchBtn.addEventListener("click", () =>
    withGuard(async () => {
      const person = selectedPerson();
      const result = await client.search(person, searchBox.value);
      if (person !== selectedPerson()) return;
      const hits = result.hits ?? [];
      renderSources(result.sources || []);
      answer.textContent = hits
        .map((hit) => `${hit.job} (${hit.task}) · ${hit.snippet || ""}`)
        .join("\n") || t("No results yet.");
      metaBox.replaceChildren(
        el("div", {
          text: `search hits=${hits.length} revision=${result.revision || "—"}`,
        }),
      );
    }),
  );

  askBtn.addEventListener("click", () =>
    withGuard(async () => {
      const person = selectedPerson();
      const asked = question.value;
      const result = await client.ask(person, asked);
      if (person !== selectedPerson() || result.person !== person) return;
      renderSources(result.sources);
      answer.textContent = result.answer;
      recordExchange(asked, result.answer);
      metaBox.replaceChildren(
        el("div", {
          text: `ask cache=${result.cache || "—"} backend=${result.backend || "—"} confirmed=${result.confirmed}`,
        }),
        el("div", { text: `revision=${result.revision || "—"}` }),
      );
    }),
  );

  pickFolderBtn.addEventListener("click", async () => {
    let focusIntake = false;
    await withGuard(async () => {
      const selected = await pickLocalPath(true, false, "Choose folder and subfolders");
      if (typeof selected !== "string") return;
      if (!intake.panel.open) openedWithAction.add(intake.panel);
      intake.addPaths([selected]);
      intake.panel.open = true;
      focusIntake = true;
      await intake.load();
    });
    if (focusIntake) intake.focusPaths();
  });

  pickFilesBtn.addEventListener("click", () =>
    withGuard(async () => {
      const selected = await pickLocalPath(false, true, "Choose files");
      if (!selected) return;
      const list = [...new Set(Array.isArray(selected) ? selected : [selected])];
      selectionLimitExceeded = list.length > 50;
      if (!selectionLimitExceeded) {
        pickedFiles = list;
        inspectionJob = "";
      }
      renderPickedPaths();
    }),
  );

  clearPickedFilesBtn.addEventListener("click", () => {
    pickedFiles = [];
    inspectionJob = "";
    selectionLimitExceeded = false;
    renderPickedPaths();
    syncControls();
    pickFilesBtn.focus();
  });

  inspectFilesBtn.addEventListener("click", () => withGuard(async () => {
    const result = await client.execute<{ job: string }>("source.inspect", {
      person: selectedPerson(), files: pickedFiles,
    });
    pickedFiles = [];
    inspectionJob = result.job;
    selectionLimitExceeded = false;
    renderPickedPaths();
    await showJob(result.job);
  }));

  sampleCreateBtn.addEventListener("click", () =>
    withGuard(async () => {
      const previous = selectedPerson();
      await client.sampleCreate();
      const changed = await refreshPeople(previous);
      const person = selectedPerson();
      if (!person) {
        showError("Create a profile first.");
        return;
      }
      if (changed) await loadProfileContext();
      else {
        renderReports(await client.reportMetadata(person));
      }
      answer.textContent = t("Four demo profiles, small files");
      sources.replaceChildren();
      metaBox.replaceChildren(el("div", { text: "sample.create completed (synthetic only)" }));
    }),
  );

  aiStatusBtn.addEventListener("click", () =>
    withGuard(async () => {
      const status = await client.aiStatus();
      aiFeedback.textContent = JSON.stringify(status, null, 2);
      aiFeedback.hidden = false;
    }),
  );

  aiStopBtn.addEventListener("click", () => {
    if (stopBusy) return;
    void (async () => {
      showError("");
      stopBusy = true;
      syncControls();
      try {
        const stopped = await client.aiStop();
        streamGeneration += 1;
        if (streaming) {
          answer.textContent = "";
          sources.replaceChildren();
        }
        aiFeedback.textContent =
          typeof stopped === "undefined" || stopped === null
            ? "Local model runtime stop requested."
            : JSON.stringify(stopped, null, 2);
        aiFeedback.hidden = false;
      } catch (err) {
        showError(err instanceof Error ? err.message : String(err));
      } finally {
        stopBusy = false;
        syncControls();
        queueMicrotask(loadPendingPanel);
      }
    })();
  });

  function recordExchange(asked: string, reply: string): void {
    lastExchange = reply.trim() ? `Question: ${asked}\n\nUnconfirmed answer: ${reply}` : "";
    saveExchange.disabled = !lastExchange;
  }

  streamBtn.addEventListener("click", () =>
    withGuard(async () => {
      const generation = streamGeneration;
      const person = selectedPerson();
      const asked = question.value;
      const includeSaved = useMemory.checked;
      useMemory.checked = false;
      lastExchange = "";
      saveExchange.disabled = true;
      let terminal = "";
      let failure = "";
      streaming = true;
      answer.textContent = "";
      sources.replaceChildren();
      try {
        await client.streamReport(person, asked, (event: StreamEvent) => {
          if (generation !== streamGeneration || terminal || (event.person && event.person !== person)) return;
          if (event.event === "start") {
            failure = "";
            answer.textContent = "";
            sources.replaceChildren();
          } else if (event.event === "token" && event.text) {
            answer.append(event.text);
          } else if (event.event === "done") {
            terminal = "done";
            streaming = false;
            answer.textContent = event.answer ?? answer.textContent;
            recordExchange(asked, answer.textContent ?? "");
            renderSources(event.sources || []);
            metaBox.replaceChildren(el("div", {
              text: `stream adapter=${event.adapter || "—"} cache=${event.cache || "—"} confirmed=${event.confirmed}`,
            }));
          } else if (event.event === "error") {
            failure = event.detail || "Local model failed.";
          } else if (event.event === "cancelled") {
            terminal = "cancelled";
            streaming = false;
            answer.textContent = t("Cancelled");
            sources.replaceChildren();
          }
        }, includeSaved);
        if (generation === streamGeneration && !terminal) {
          throw new Error(failure || "The local report stream ended before completion.");
        }
      } catch (err) {
        if (generation === streamGeneration && !terminal) {
          answer.textContent = "";
          sources.replaceChildren();
          throw err;
        }
      } finally {
        streaming = false;
      }
    }),
  );

  function connectWorkspace(): void {
    void withGuard(async () => {
      try {
        await loadPresentation();
      } catch {
        // The preview can still connect to an older local workspace service.
      }
      try {
        await refreshPeople(selectedPerson());
      } catch (error) {
        reconnect.hidden = false;
        throw error;
      }
      reconnect.hidden = true;
      if (!selectedPerson()) {
        showError("Create a profile first.");
        return;
      }
      await loadProfileContext();
    });
  }
  reconnect.addEventListener("click", connectWorkspace);
  connectWorkspace();
}
