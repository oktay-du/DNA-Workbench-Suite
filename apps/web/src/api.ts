/** Loopback / desktop-bridge client for the existing suite command bus. */

const COMMAND_TIMEOUT_MS = 180_000;
const STREAM_IDLE_TIMEOUT_MS = 125_000;

export type ExecuteResult<T = unknown> = {
  result: T;
  ok?: boolean;
  error?: string;
  code?: string;
};

async function readEnvelope<T>(response: Response): Promise<Partial<ExecuteResult<T>>> {
  const value: unknown = await response.json().catch(() => null);
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  return value as Partial<ExecuteResult<T>>;
}

function failureMessage(payload: Partial<ExecuteResult>, response: Response, fallback: string): string {
  if (typeof payload.error === "string" && payload.error) return payload.error;
  if (!response.ok) return response.statusText || `${fallback} (HTTP ${response.status})`;
  return fallback;
}

function parseStreamLine(line: string): unknown {
  try {
    return JSON.parse(line);
  } catch {
    throw new Error("Invalid local report event.");
  }
}

function reportEvents(value: unknown): unknown[] {
  const events = (value as { events?: unknown } | null)?.events;
  if (!Array.isArray(events)) throw new Error("Invalid local report stream.");
  return events;
}

function validateReportEvent(input: unknown, person: string): StreamEvent {
  const event = input as StreamEvent | null;
  if (!event || typeof event.event !== "string" || !event.event ||
      (event.person !== undefined && event.person !== person) ||
      [event.text, event.answer, event.detail].some((value) => value !== undefined && typeof value !== "string") ||
      (event.source !== undefined && !profileSource(event.source, person)) ||
      (event.sources !== undefined && !profileSources(event.sources, person))) {
    throw new Error("Invalid local report event.");
  }
  return event;
}

export type ReportSource = {
  person: string;
  job: string;
  task: string;
  completed?: string | null;
};

function profileSource(item: ReportSource, person: string): boolean {
  return Boolean(item && item.person === person && typeof item.job === "string" && typeof item.task === "string");
}

function profileSources(items: ReportSource[], person: string): boolean {
  return Array.isArray(items) && items.every((item) => profileSource(item, person));
}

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
  detail?: string;
  first_token_ms?: number | null;
};

export type ExecuteTransport = (
  command: string,
  args: Record<string, unknown>,
) => Promise<unknown>;

type ReportTransport = (
  args: { person: string; question: string; use_memory: boolean },
  onEvent: (event: unknown) => void,
) => Promise<void>;

export type SuiteClientOptions = {
  /** Required for same-origin HTTP; unused when a desktop transport is set. */
  token?: string;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  /** Prefer this for Tauri so the webview never cross-origin fetches loopback. */
  transport?: ExecuteTransport;
  reportTransport?: ReportTransport;
};

export class SuiteClient {
  readonly token: string;
  readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly transport?: ExecuteTransport;
  private readonly reportTransport?: ReportTransport;

  constructor(options: SuiteClientOptions) {
    this.transport = options.transport;
    this.reportTransport = options.reportTransport;
    this.token = options.token || "";
    this.baseUrl = (options.baseUrl || "").replace(/\/$/, "");
    this.fetchImpl = options.fetchImpl || fetch.bind(globalThis);
    if (!this.transport && !this.token) {
      throw new Error("Local session token is required.");
    }
  }

  get usesDesktopBridge(): boolean {
    return this.transport !== undefined;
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
      signal: AbortSignal.timeout(COMMAND_TIMEOUT_MS),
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
    const payload = await readEnvelope<T>(response);
    if (!response.ok || payload.ok === false || payload.error) {
      throw new Error(failureMessage(payload, response, "Command failed"));
    }
    if (!("result" in payload)) throw new Error("Invalid local workspace response.");
    return payload.result as T;
  }

  workspaceSnapshot(): Promise<{
    people: Array<{ id: string; label?: string; name?: string }>;
  }> {
    return this.execute("workspace.snapshot", {});
  }

  async reportMetadata(person: string): Promise<ReportMetadata> {
    const result = await this.execute<ReportMetadata>("reports.metadata", { person });
    if (result?.person !== person || !Array.isArray(result.reports)) {
      throw new Error("Invalid profile report response.");
    }
    return result;
  }

  async ask(person: string, question: string): Promise<AskResult> {
    const result = await this.execute<AskResult>("reports.ask", { person, question });
    if (result?.person !== person || !profileSources(result.sources, person)) {
      throw new Error("Invalid profile report response.");
    }
    return result;
  }

  reportStream(person: string, question: string, useMemory = false): Promise<{ events: StreamEvent[] }> {
    return this.execute("ai.report_stream", { person, question, ...(useMemory ? { use_memory: true } : {}) });
  }

  async streamReport(person: string, question: string, onEvent: (event: StreamEvent) => void, useMemory = false): Promise<void> {
    const deliver = (event: unknown) => onEvent(validateReportEvent(event, person));
    if (this.reportTransport) {
      let failure: { error: unknown } | undefined;
      await this.reportTransport({ person, question, use_memory: useMemory }, (event) => {
        if (failure) return;
        try {
          deliver(event);
        } catch (error) {
          // A native channel callback is outside the invoking promise.
          failure = { error };
        }
      });
      if (failure) throw failure.error;
      return;
    }
    if (this.transport) {
      reportEvents(await this.reportStream(person, question, useMemory)).forEach(deliver);
      return;
    }
    const request = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const waitForProgress = () => {
      clearTimeout(timer);
      timer = setTimeout(
        () => request.abort(new Error("Local report stream timed out.")),
        STREAM_IDLE_TIMEOUT_MS,
      );
    };
    waitForProgress();
    let reader: ReadableStreamDefaultReader<string> | undefined;
    let pending = "";
    try {
      const response = await this.fetchImpl(`${this.baseUrl}/agent/report-stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-DNA-Token": this.token },
        body: JSON.stringify({ person, question, use_memory: useMemory }),
        cache: "no-store",
        signal: request.signal,
      });
      if (!response.ok) {
        const payload = await readEnvelope(response);
        if (payload.code === "UNKNOWN_ENDPOINT") {
          if (useMemory) throw new Error("Saved AI context requires an updated local workspace service.");
          clearTimeout(timer);
          reportEvents(await this.reportStream(person, question)).forEach(deliver);
          return;
        }
        throw new Error(failureMessage(payload, response, "Unable to open the local report stream."));
      }
      if (!response.body) throw new Error("Local report stream body missing.");
      reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      waitForProgress();
      for (;;) {
        const chunk = await reader.read();
        if (chunk.done) break;
        waitForProgress();
        const lines = (pending + chunk.value).split("\n");
        pending = lines.pop() ?? "";
        if (pending.length > 1024 * 1024 || lines.some((line) => line.length > 1024 * 1024)) {
          throw new Error("Oversized local report event.");
        }
        for (const line of lines) {
          if (line.trim()) deliver(parseStreamLine(line));
        }
      }
      if (pending.trim()) throw new Error("Incomplete local report event.");
    } catch (error) {
      if (request.signal.aborted) throw request.signal.reason;
      throw error;
    } finally {
      clearTimeout(timer);
      if (reader) {
        await reader.cancel().catch(() => {});
        reader.releaseLock();
      }
    }
  }

  async search(person: string, query: string): Promise<{
    hits: Array<{ person: string; job: string; task: string; snippet?: string }>;
    sources: ReportSource[];
    revision?: string;
  }> {
    const result = await this.execute<{
      person: string;
      hits: Array<ReportSource & { snippet?: string }>;
      sources: ReportSource[];
      revision?: string;
    }>("reports.search", { person, query });
    if (result?.person !== person || !profileSources(result.sources, person) || !profileSources(result.hits, person)) {
      throw new Error("Invalid profile report response.");
    }
    return result;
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

export function tauriReportTransport(invoke: TauriInvoke): ReportTransport | undefined {
  type EventChannel = new (onEvent: (event: unknown) => void) => unknown;
  const Channel = (globalThis as {
    __TAURI__?: { core?: { Channel?: EventChannel } };
  }).__TAURI__?.core?.Channel;
  if (!Channel) return undefined;
  return async (args, onEvent) => {
    try {
      await invoke("suite_report_stream", { arguments: args, events: new Channel(onEvent) });
    } catch (error) {
      if (error !== "REPORT_STREAM_UNSUPPORTED") throw error;
      if (args.use_memory) throw new Error("Saved AI context requires an updated local workspace service.");
      const { person, question } = args;
      const result = await tauriExecuteTransport(invoke)("ai.report_stream", { person, question });
      reportEvents(result).forEach(onEvent);
    }
  };
}
