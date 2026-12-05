import "./styles.css";
import {
  SuiteClient,
  readInjectedToken,
  tauriExecuteTransport,
  tauriInvoke,
} from "./api";
import { mountApp } from "./ui";

type HostStatus = {
  control?: { token?: string; url?: string } | null;
  error?: string | null;
  bridge?: boolean;
};

async function boot(): Promise<void> {
  const root = document.getElementById("root");
  if (!root) throw new Error("Missing #root");

  const invoke = tauriInvoke();
  if (invoke) {
    const status = (await invoke("host_status")) as HostStatus;
    if (!status.control && status.error) {
      root.replaceChildren();
      const message = document.createElement("p");
      message.className = "error";
      message.style.padding = "2rem";
      message.textContent =
        status.error +
        " Start dna_cli.py serve or DNA_Launcher.exe. Legacy UI remains at /app.";
      root.append(message);
      return;
    }
    // Desktop preview talks to the suite only through the Rust bridge (no CORS).
    mountApp(root, new SuiteClient({ transport: tauriExecuteTransport(invoke) }));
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
