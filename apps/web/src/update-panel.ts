import { el } from "./dom";
import { actionButton, labeledInput, statusLine, type PanelContext } from "./profile-panels";

type UpdateStatus = {
  installed: string;
  instance?: string;
  blocked: string;
  job: { phase?: "running" | "failed" | "installed"; target?: string; error?: string };
};
type UpdateOffer = {
  installed: string; instance?: string; latest: string; available: boolean; status: string;
  review_id?: string; size?: number; digest?: string;
};

export function updatePanel(context: PanelContext) {
  const panel = el("details", {}, [el("summary", { label: "Application updates" })]);
  const channel = el("input", { type: "checkbox" });
  const confirm = el("input", { type: "checkbox" });
  const installed = statusLine();
  const result = statusLine();
  const offerLabel = el("p", { className: "muted" });
  const details = el("p", { className: "muted", style: "overflow-wrap: anywhere" });
  let state: UpdateStatus | undefined;
  let offer: UpdateOffer | undefined;
  let message = "";
  let busy = false;
  let disabled = false;
  let needsStatus = false;

  function render(): void {
    const active = state?.job.phase === "running";
    const applied = state?.job.phase === "installed";
    const ready = Boolean(state && !needsStatus && !state.blocked && !active && !applied && !busy && !disabled);
    channel.disabled = !ready;
    check.disabled = !ready;
    refresh.disabled = busy || disabled;
    panel.setAttribute("aria-busy", String(busy || active));
    confirm.disabled = !ready || !offer?.available;
    install.disabled = confirm.disabled || !confirm.checked;
    versionLine(installed, "Installed version", state?.installed);
    versionLine(
      offerLabel, offer && !offer.available ? "Checked version" : "Selected version",
      offer?.latest || state?.job.target,
    );
    if (offer?.available && offer.size && offer.digest) {
      const size = offer.size;
      const [value, unit]: [number, string] = size >= 1048576 ? [size / 1048576, "MiB"] :
        size >= 1024 ? [size / 1024, "KiB"] : [size, "B"];
      const number = new Intl.NumberFormat(document.documentElement.lang || "en",
        { maximumFractionDigits: 1 }).format(value);
      details.replaceChildren(
        context.t("Download size") + " · " + number + " " + unit + " · ",
        el("bdi", { dir: "ltr", text: offer.digest }),
      );
    } else details.replaceChildren();
    const phase = active ? "Installing the application update…" :
      applied ? "Update installed. Restart DNA Workbench and its local service." :
        state?.job.phase === "failed" ? state.job.error : "";
    result.textContent = context.t(message || state?.blocked || phase || offer?.status || "");
  }

  function versionLine(node: HTMLElement, label: string, version: string | undefined): void {
    node.replaceChildren();
    if (version) node.append(context.t(label) + " · ", el("bdi", { dir: "ltr", text: version }));
  }

  function clearOffer(): void {
    offer = undefined;
    confirm.checked = false;
  }

  async function readStatus(): Promise<void> {
    try {
      state = await context.client.execute<UpdateStatus>("app.update.status");
    } catch (error) {
      state = undefined;
      throw error;
    }
    if (state.blocked || state.job.phase === "installed" || state.job.phase === "running" ||
        (offer && (offer.installed !== state.installed ||
          (offer.instance !== undefined && offer.instance !== state.instance)))) clearOffer();
    render();
  }

  async function perform(action: () => Promise<void>): Promise<void> {
    if (busy || disabled) return;
    busy = true;
    message = "";
    render();
    try {
      await action();
    } catch (error) {
      clearOffer();
      message = error instanceof Error ? error.message : String(error);
    } finally {
      busy = false;
      render();
      loadWhenReady();
    }
  }

  async function waitForUpdate(): Promise<void> {
    for (let poll = 0; state?.job.phase === "running" && poll < 300; poll += 1) {
      await new Promise<void>((resolve) => setTimeout(resolve, 1000));
      if (!panel.open || disabled) {
        needsStatus = panel.open;
        return;
      }
      await readStatus();
    }
    if (state?.job.phase === "running") message = "Update still running. Refresh status to continue watching.";
  }

  async function refreshProgress(): Promise<void> {
    await readStatus();
    await waitForUpdate();
  }

  const refresh = actionButton("Refresh status", () => perform(refreshProgress));
  const check = actionButton("Check updates", () => perform(async () => {
    clearOffer();
    message = "Checking for updates…";
    render();
    offer = await context.client.execute<UpdateOffer>("app.update.check", { include_preview: channel.checked });
    await readStatus();
    message = "";
  }));
  const install = actionButton("Install update", () => {
    if (!offer?.available || !confirm.checked) return;
    const target = offer.latest;
    const reviewId = offer.review_id;
    perform(async () => {
      clearOffer();
      state = await context.client.execute<UpdateStatus>("app.update.install", {
        include_preview: channel.checked, target, confirmed: true, review_id: reviewId,
      });
      render();
      await waitForUpdate();
    });
  });

  channel.addEventListener("change", () => {
    clearOffer();
    message = "";
    render();
  });
  confirm.addEventListener("change", render);
  panel.addEventListener("toggle", () => {
    needsStatus = panel.open;
    loadWhenReady();
  });
  function loadWhenReady(): void {
    if (!needsStatus || !panel.open || busy || disabled) return;
    needsStatus = false;
    perform(refreshProgress);
  }
  panel.append(
    installed,
    labeledInput("Include preview releases", channel),
    el("div", { className: "actions" }, [check, refresh]),
    offerLabel,
    details,
    labeledInput("I confirm installing the selected version.", confirm),
    install,
    result,
  );
  render();
  return {
    panel, refreshLabels: render,
    disable(value: boolean) {
      disabled = value;
      render();
      if (!disabled && needsStatus) queueMicrotask(loadWhenReady);
    },
  };
}
