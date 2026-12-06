import { el } from "./dom";
import { actionButton, labeledInput, statusLine, type PanelContext } from "./profile-panels";

type UpdateStatus = {
  installed: string;
  blocked: string;
  job: { phase?: "running" | "failed" | "installed"; target?: string; error?: string };
};
type UpdateOffer = { installed: string; latest: string; available: boolean; status: string };

export function updatePanel(context: PanelContext) {
  const panel = el("details", {}, [el("summary", { label: "Application updates" })]);
  const channel = el("input", { type: "checkbox" });
  const confirm = el("input", { type: "checkbox" });
  const installed = statusLine();
  const result = statusLine();
  const offerLabel = el("p", { className: "muted" });
  let state: UpdateStatus | undefined;
  let offer: UpdateOffer | undefined;
  let message = "";
  let busy = false;
  let disabled = false;

  function render(): void {
    const active = state?.job.phase === "running";
    const applied = state?.job.phase === "installed";
    const ready = Boolean(state && !state.blocked && !active && !applied && !busy && !disabled);
    channel.disabled = !ready;
    check.disabled = !ready;
    refresh.disabled = busy || disabled;
    panel.setAttribute("aria-busy", String(busy || active));
    confirm.disabled = !ready || !offer?.available;
    install.disabled = confirm.disabled || !confirm.checked;
    installed.textContent = state ? `${context.t("Installed version")} · ${state.installed}` : "";
    const target = offer?.available ? offer.latest : state?.job.target;
    offerLabel.textContent = target ? `${context.t("Selected version")} · ${target}` : "";
    const phase = active ? "Installing the application update…" :
      applied ? "Update installed. Restart DNA Workbench and its local service." :
        state?.job.phase === "failed" ? state.job.error : "";
    result.textContent = context.t(message || state?.blocked || phase || offer?.status || "");
  }

  function clearOffer(): void {
    offer = undefined;
    confirm.checked = false;
  }

  async function readStatus(): Promise<void> {
    state = await context.client.execute<UpdateStatus>("app.update.status");
    if (state.blocked || state.job.phase === "installed") clearOffer();
    render();
  }

  function perform(action: () => Promise<void>): void {
    if (busy || disabled) return;
    busy = true;
    message = "";
    render();
    void context.guard(async () => {
      try {
        await action();
      } catch (error) {
        message = error instanceof Error ? error.message : String(error);
      } finally {
        busy = false;
        render();
      }
    });
  }

  async function waitForUpdate(): Promise<void> {
    for (let poll = 0; state?.job.phase === "running" && poll < 300; poll += 1) {
      await new Promise<void>((resolve) => setTimeout(resolve, 1000));
      await readStatus();
    }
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
    message = "";
  }));
  const install = actionButton("Install update", () => {
    if (!offer?.available || !confirm.checked) return;
    const target = offer.latest;
    perform(async () => {
      clearOffer();
      state = await context.client.execute<UpdateStatus>("app.update.install", {
        include_preview: channel.checked, target, confirmed: true,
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
    if (panel.open) perform(refreshProgress);
  });
  panel.append(
    installed,
    labeledInput("Include preview releases", channel),
    el("div", { className: "actions" }, [check, refresh]),
    offerLabel,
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
    },
  };
}
