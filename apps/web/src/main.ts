import "./styles.css";
import {
  SuiteClient,
  readInjectedToken,
  tauriExecuteTransport,
  tauriInvoke,
  tauriReportTransport,
} from "./api";
import { mountApp } from "./ui";

type HostStatus = {
  control?: { url?: string; has_token?: boolean } | null;
  error?: string | null;
  bridge?: boolean;
};

async function boot(): Promise<void> {
  const root = document.getElementById("root");
  if (!root) throw new Error("Missing #root");

  const invoke = tauriInvoke();
  if (invoke) {
    let status: HostStatus | null;
    try {
      status = (await invoke("host_status")) as HostStatus | null;
    } catch {
      status = null;
    }
    const control = status?.control;
    if (typeof control?.url !== "string" || !control.url.trim() || control.has_token === false) {
      root.replaceChildren();
      const panel = document.createElement("main");
      panel.className = "workspace";
      const heading = document.createElement("h1");
      heading.textContent = status ? "Start the local workspace" : "The local workspace could not be reached";
      const message = document.createElement("p");
      message.textContent =
        "Open DNA_Launcher.exe. When the workspace is ready, reconnect this preview. For headless use, start dna_cli.py serve.";
      const detail = document.createElement("p");
      detail.setAttribute("role", "status");
      detail.textContent = status?.error ?? "";
      const retry = document.createElement("button");
      retry.type = "button";
      retry.textContent = "Reconnect";
      retry.addEventListener("click", () => {
        retry.disabled = true;
        void boot().catch(() => {
          message.textContent = "The local workspace could not be reached. Try reconnecting again.";
          retry.disabled = false;
        });
      });
      panel.append(heading, message, detail, retry);
      root.append(panel);
      return;
    }
    // Desktop preview talks to the suite only through the Rust bridge (no CORS).
    mountApp(root, new SuiteClient({
      transport: tauriExecuteTransport(invoke),
      reportTransport: tauriReportTransport(invoke),
    }));
    return;
  }

  const token = readInjectedToken();
  if (!token) {
    root.replaceChildren();
    const message = document.createElement("p");
    message.className = "error";
    message.style.padding = "2rem";
    message.textContent =
      "Local session token missing. Open /v2 from dna_cli.py serve, or launch the Tauri preview against a running suite. Legacy UI remains at /app.";
    root.append(message);
    return;
  }
  mountApp(root, new SuiteClient({ token }));
}

void boot();
