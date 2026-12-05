import {
  SuiteClient,
  type AskResult,
  type ReportMetadata,
  type StreamEvent,
} from "./api";

type Person = { id: string; label?: string; name?: string };

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Record<string, string> = {},
  children: Array<Node | string> = [],
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "className") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

export function mountApp(root: HTMLElement, client: SuiteClient): void {
  root.replaceChildren();
  const shell = el("div", { className: "app" });
  const brand = el("div", { className: "brand-row" }, [
    el("h1", { className: "brand" }, [
      "DNA Workbench",
      el("small", {}, ["Personal genomics · Suite 2.0 preview"]),
    ]),
    el("span", { className: "badge", text: "Legacy /app remains default" }),
  ]);

  const sidebar = el("section", { className: "panel" });
  const main = el("section", { className: "panel" });
  const layout = el("div", { className: "layout" }, [sidebar, main]);
  const error = el("p", { className: "error", role: "alert" });

  sidebar.append(
    el("h2", { text: "Profile" }),
    el("label", { for: "person", text: "Synthetic demo profile" }),
  );
  const personSelect = el("select", { id: "person", "aria-label": "Profiles" });
  sidebar.append(personSelect);
  const loadMeta = el("button", { type: "button", className: "secondary", text: "Load reports" });
  const searchBtn = el("button", { type: "button", className: "secondary", text: "Search reports" });
  const askBtn = el("button", { type: "button", text: "Ask with sources" });
  const streamBtn = el("button", { type: "button", className: "secondary", text: "Stream guess" });
  const pickFolderBtn = el("button", {
    type: "button",
    className: "secondary",
    text: "Choose folder",
  });
  const pickFilesBtn = el("button", {
    type: "button",
    className: "secondary",
    text: "Choose files",
  });
  const sampleCreateBtn = el("button", {
    type: "button",
    className: "secondary",
    text: "Create synthetic samples",
  });
  const aiStatusBtn = el("button", {
    type: "button",
    className: "secondary",
    text: "AI status",
  });
  const aiStopBtn = el("button", {
    type: "button",
    className: "secondary",
    text: "Stop local AI",
  });
  const pickedPaths = el("p", { className: "muted", id: "picked-paths" });
  pickedPaths.textContent = "Native dialogs require the Tauri desktop preview.";
  const searchBox = el("input", {
    id: "search-query",
    type: "search",
    "aria-label": "Report search",
    placeholder: "Keywords: job, task, artifact…",
  }) as HTMLInputElement;
  searchBox.value = "vcf_qc summary";
  const question = el("textarea", {
    id: "question",
    "aria-label": "Question",
    placeholder: "Ask about completed local report metadata…",
  }) as HTMLTextAreaElement;
  question.value = "Which completed local reports exist for this profile?";
  sidebar.append(
    el("label", { for: "search-query", text: "Report search" }),
    searchBox,
    el("label", { for: "question", text: "Question" }),
    question,
    el("div", { className: "actions" }, [loadMeta, searchBtn, askBtn, streamBtn]),
    el("div", { className: "actions" }, [sampleCreateBtn, aiStatusBtn, aiStopBtn]),
    el("div", { className: "actions" }, [pickFolderBtn, pickFilesBtn]),
    pickedPaths,
    el(
      "p",
      { className: "disclaimer" },
      [
        "Answers stay local, cite completed jobs only, and are not a diagnosis. Synthetic samples and chosen paths stay on this device and are not uploaded.",
      ],
    ),
  );

  main.append(
    el("h2", { text: "Report overview" }),
    el(
      "p",
      { className: "muted" },
      [
        "Uses workspace.snapshot, sample.create, reports.*, ai.status/stop and ai.report_stream over the existing command bus.",
      ],
    ),
  );
  const metaBox = el("div", { className: "meta" });
  const reportList = el("ul", { className: "report-list" });
  const answerTitle = el("h2", { text: "Answer" });
  const answer = el("p", { className: "answer" });
  const sources = el("ol", { className: "sources" });
  main.append(metaBox, reportList, answerTitle, answer, sources, error);

  shell.append(brand, layout);
  root.append(shell);

  let people: Person[] = [];
  let actionBusy = false;
  let stopBusy = false;

  function selectedPerson(): string {
    return personSelect.value;
  }

  function syncControls(): void {
    const busy = actionBusy || stopBusy;
    loadMeta.disabled = busy;
    searchBtn.disabled = busy;
    askBtn.disabled = busy;
    streamBtn.disabled = busy;
    sampleCreateBtn.disabled = busy;
    aiStatusBtn.disabled = busy;
    pickFolderBtn.disabled = busy;
    pickFilesBtn.disabled = busy;
    personSelect.disabled = busy;
    // Stop stays available during a guarded action so it can interrupt a stream,
    // but not while another stop request is already in flight.
    aiStopBtn.disabled = stopBusy;
  }

  function setBusy(busy: boolean): void {
    actionBusy = busy;
    syncControls();
  }

  async function refreshPeople(preferredId?: string): Promise<void> {
    const listed = await client.workspaceSnapshot();
    people = listed.people || [];
    personSelect.replaceChildren();
    if (!people.length) {
      personSelect.append(el("option", { value: "", text: "No profiles — create synthetic samples" }));
      return;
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
  }

  async function nativeDialog() {
    try {
      return await import("@tauri-apps/plugin-dialog");
    } catch {
      return null;
    }
  }

  function showError(message: string): void {
    error.textContent = message;
  }

  function renderReports(document: ReportMetadata): void {
    metaBox.replaceChildren(
      el("div", {
        text: `person=${document.person} cache=${document.cache || "—"} backend=${document.backend || "—"}`,
      }),
      el("div", { text: `revision=${document.revision || "—"}` }),
    );
    reportList.replaceChildren();
    const reports = document.reports || [];
    if (!reports.length) {
      reportList.append(el("li", { className: "muted", text: "No completed report metadata." }));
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

  async function withGuard(fn: () => Promise<void>): Promise<void> {
    showError("");
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      showError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  loadMeta.addEventListener("click", () =>
    withGuard(async () => {
      const document = await client.reportMetadata(selectedPerson());
      renderReports(document);
      answer.textContent = "";
      sources.replaceChildren();
    }),
  );

  searchBtn.addEventListener("click", () =>
    withGuard(async () => {
      const result = await client.search(selectedPerson(), searchBox.value);
      renderSources(result.sources || []);
      answer.textContent = (result.hits || [])
        .map((hit) => `${hit.job} (${hit.task}) · ${hit.snippet || ""}`)
        .join("\n");
      metaBox.replaceChildren(
        el("div", {
          text: `search hits=${(result.hits || []).length} revision=${result.revision || "—"}`,
        }),
      );
    }),
  );

  askBtn.addEventListener("click", () =>
    withGuard(async () => {
      const result = await client.ask(selectedPerson(), question.value);
      renderSources(result.sources);
      answer.textContent = result.answer;
      metaBox.replaceChildren(
        el("div", {
          text: `ask cache=${result.cache || "—"} backend=${result.backend || "—"} confirmed=${result.confirmed}`,
        }),
        el("div", { text: `revision=${result.revision || "—"}` }),
      );
    }),
  );

  pickFolderBtn.addEventListener("click", () =>
    withGuard(async () => {
      const dialog = await nativeDialog();
      if (!dialog) {
        showError("Folder picker is only available in the Tauri desktop preview.");
        return;
      }
      const selected = await dialog.open({
        directory: true,
        multiple: false,
        title: "Select local data folder",
      });
      pickedPaths.textContent = selected
        ? `Folder: ${String(selected)}`
        : "Folder selection cancelled.";
    }),
  );

  pickFilesBtn.addEventListener("click", () =>
    withGuard(async () => {
      const dialog = await nativeDialog();
      if (!dialog) {
        showError("File picker is only available in the Tauri desktop preview.");
        return;
      }
      const selected = await dialog.open({
        multiple: true,
        title: "Select local files",
      });
      if (!selected) {
        pickedPaths.textContent = "File selection cancelled.";
        return;
      }
      const list = Array.isArray(selected) ? selected : [selected];
      pickedPaths.textContent = `Files (${list.length}): ${list.join(", ")}`;
    }),
  );

  sampleCreateBtn.addEventListener("click", () =>
    withGuard(async () => {
      await client.sampleCreate();
      await refreshPeople();
      if (!selectedPerson()) {
        showError("Synthetic samples were requested, but no profiles are listed yet.");
        return;
      }
      const document = await client.reportMetadata(selectedPerson());
      renderReports(document);
      answer.textContent =
        "Added the four synthetic demo profiles when they were missing. Existing people were left unchanged.";
      sources.replaceChildren();
      metaBox.replaceChildren(el("div", { text: "sample.create completed (synthetic only)" }));
    }),
  );

  aiStatusBtn.addEventListener("click", () =>
    withGuard(async () => {
      const status = await client.aiStatus();
      answer.textContent = JSON.stringify(status, null, 2);
      sources.replaceChildren();
      metaBox.replaceChildren(el("div", { text: "ai.status" }));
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
        answer.textContent =
          typeof stopped === "undefined" || stopped === null
            ? "Local model runtime stop requested."
            : JSON.stringify(stopped, null, 2);
        sources.replaceChildren();
        metaBox.replaceChildren(el("div", { text: "ai.stop" }));
      } catch (err) {
        showError(err instanceof Error ? err.message : String(err));
      } finally {
        stopBusy = false;
        syncControls();
      }
    })();
  });

  streamBtn.addEventListener("click", () =>
    withGuard(async () => {
      const payload = await client.reportStream(selectedPerson(), question.value);
      const events = payload.events || [];
      const tokens: string[] = [];
      const cited: AskResult["sources"] = [];
      for (const event of events as StreamEvent[]) {
        if (event.event === "token" && event.text) tokens.push(event.text);
        if (event.event === "source" && event.source) cited.push(event.source);
        if (event.event === "done") {
          answer.textContent = event.answer || tokens.join("");
          renderSources(event.sources || cited);
          metaBox.replaceChildren(
            el("div", {
              text: `stream adapter=${event.adapter || "—"} cache=${event.cache || "—"} confirmed=${event.confirmed}`,
            }),
            el("div", { text: `revision=${event.revision || "—"}` }),
          );
        }
      }
      if (!answer.textContent) answer.textContent = tokens.join("");
      if (!sources.childElementCount) renderSources(cited);
    }),
  );

  void withGuard(async () => {
    await refreshPeople();
    if (!selectedPerson()) {
      showError("No profiles found. Create synthetic demos with Create synthetic samples first.");
      return;
    }
    const document = await client.reportMetadata(selectedPerson());
    renderReports(document);
  });
}
