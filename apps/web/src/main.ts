import "./styles.css";
import { SuiteClient, readInjectedToken } from "./api";
import { mountApp } from "./ui";

type HostStatus = {
  control?: { token?: string; url?: string } | null;
  error?: string | null;
};

async function resolveSession(): Promise<{ token: string; baseUrl: string }> {
  const injected = readInjectedToken();
  if (injected) {
    return { token: injected, baseUrl: "" };
  }
  try {
    const invoke = (globalThis as {
      __TAURI__?: { core?: { invoke?: (cmd: string) => Promise<HostStatus> } };
    }).__TAURI__?.core?.invoke;
    if (!invoke) return { token: "", baseUrl: "" };
    const status = await invoke("host_status");
    return {
      token: status.control?.token || "",
      baseUrl: (status.control?.url || "").replace(/\/$/, ""),
    };
  } catch {
    return { token: "", baseUrl: "" };
  }
}

async function boot(): Promise<void> {
  const root = document.getElementById("root");
  if (!root) throw new Error("Missing #root");
  const session = await resolveSession();
  if (!session.token) {
    root.replaceChildren();
    const message = document.createElement("p");
    message.className = "error";
    message.style.padding = "2rem";
    message.textContent =
      "Local session token missing. Open /v2 from dna_cli.py serve, or launch the Tauri preview against a running suite. Legacy UI remains at /app.";
    root.append(message);
    return;
  }
  mountApp(root, new SuiteClient({ token: session.token, baseUrl: session.baseUrl }));
}

void boot();
