/** Loopback client for the existing suite command bus. */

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

export type SuiteClientOptions = {
  token: string;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
};

export class SuiteClient {
  readonly token: string;
  readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(options: SuiteClientOptions) {
    if (!options.token) {
      throw new Error("Local session token is required.");
    }
    this.token = options.token;
    this.baseUrl = (options.baseUrl || "").replace(/\/$/, "");
    this.fetchImpl = options.fetchImpl || fetch.bind(globalThis);
  }

  async execute<T = unknown>(
    command: string,
    args: Record<string, unknown> = {},
  ): Promise<T> {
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
