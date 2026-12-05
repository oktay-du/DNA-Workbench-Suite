/** Loopback / desktop-bridge client for the existing suite command bus. */

export type ExecuteResult<T = unknown> = {
  result: T;
  error?: string;
  code?: string;
};

export type ReportSource = {
  person: string;
  job: string;
  task: string;
  completed?: string | null;
};

export type ReportMetadata = {
  person: string;
  reports: Array<{
    job: string;
    task: string;
    completed?: string | null;
  }>;
  revision?: string;
  cache?: string;
  backend?: string;
};

export type AskResult = {
  person: string;
  question: string;
  answer: string;
  sources: ReportSource[];
  revision?: string;
  cache?: string;
  backend?: string;
  confirmed: boolean;
  adapter?: string;
};

export type StreamEvent = {
  event: string;
  person?: string;
  text?: string;
  answer?: string;
  source?: ReportSource;
  sources?: ReportSource[];
  confirmed?: boolean;
  adapter?: string;
  cache?: string;
  revision?: string;
  kind?: string;
};

export type ExecuteTransport = (
  command: string,
  args: Record<string, unknown>,
) => Promise<unknown>;

export type SuiteClientOptions = {
  /** Required for same-origin HTTP; unused when a desktop transport is set. */
  token?: string;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  /** Prefer this for Tauri so the webview never cross-origin fetches loopback. */
  transport?: ExecuteTransport;
};

export class SuiteClient {
  readonly token: string;
  readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly transport?: ExecuteTransport;

  constructor(options: SuiteClientOptions) {
    this.transport = options.transport;
    this.token = options.token || "";
    this.baseUrl = (options.baseUrl || "").replace(/\/$/, "");
    this.fetchImpl = options.fetchImpl || fetch.bind(globalThis);
    if (!this.transport && !this.token) {
      throw new Error("Local session token is required.");
    }
  }

  async execute<T = unknown>(
    command: string,
    args: Record<string, unknown> = {},
  ): Promise<T> {
    if (this.transport) {
      return (await this.transport(command, args)) as T;
    }
    const response = await this.fetchImpl(`${this.baseUrl}/agent/execute`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-DNA-Token": this.token,
      },
      body: JSON.stringify({
        command,
        arguments: args,
        request_id: crypto.randomUUID(),
      }),
    });
    const payload = (await response.json()) as ExecuteResult<T>;
    if (!response.ok || payload.error) {
      throw new Error(payload.error || response.statusText || "Command failed");
    }
    return payload.result;
  }

  workspaceSnapshot(): Promise<{
    people: Array<{ id: string; label?: string; name?: string }>;
  }> {
    return this.execute("workspace.snapshot", {});
  }

  reportMetadata(person: string): Promise<ReportMetadata> {
    return this.execute("reports.metadata", { person });
  }

  ask(person: string, question: string): Promise<AskResult> {
    return this.execute("reports.ask", { person, question });
  }

  reportStream(person: string, question: string): Promise<{ events: StreamEvent[] }> {
    return this.execute("ai.report_stream", { person, question });
  }

  search(person: string, query: string): Promise<{
    hits: Array<{ person: string; job: string; task: string; snippet?: string }>;
    sources: ReportSource[];
    revision?: string;
  }> {
    return this.execute("reports.search", { person, query });
  }

  sampleCreate(): Promise<unknown> {
    return this.execute("sample.create", {});
  }

  aiStatus(): Promise<Record<string, unknown>> {
    return this.execute("ai.status", {});
  }

  aiStop(): Promise<unknown> {
    return this.execute("ai.stop", {});
  }
}

export function readInjectedToken(): string {
  const fromWindow = (globalThis as { DNA_SUITE_TOKEN?: string }).DNA_SUITE_TOKEN;
  if (typeof fromWindow === "string" && fromWindow) {
    return fromWindow;
  }
  const meta = globalThis.document?.querySelector?.(
    'meta[name="dna-suite-token"]',
  ) as HTMLMetaElement | null;
  return meta?.content || "";
}

type TauriInvoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

export function tauriInvoke(): TauriInvoke | null {
  const invoke = (globalThis as {
    __TAURI__?: { core?: { invoke?: TauriInvoke } };
  }).__TAURI__?.core?.invoke;
  return typeof invoke === "function" ? invoke : null;
}

export function tauriExecuteTransport(invoke: TauriInvoke): ExecuteTransport {
  return async (command, args) =>
    invoke("suite_execute", {
      command,
      arguments: args,
    });
}
