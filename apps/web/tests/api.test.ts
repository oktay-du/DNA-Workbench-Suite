import { describe, expect, spyOn, test } from "bun:test";
import { SuiteClient, tauriExecuteTransport } from "../src/api";

describe("SuiteClient", () => {
  test("rejects an empty token without a desktop transport", () => {
    expect(() => new SuiteClient({ token: "" })).toThrow("Local session token");
  });

  test("posts commands with the suite token header", async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const fetchImpl = (async (url: string | URL | Request, init?: RequestInit) => {
      calls.push({ url: String(url), init: init || {} });
      return new Response(
        JSON.stringify({
          result: {
            person: "DEMO_Alex",
            reports: [{ job: "job-1", task: "demo", completed: "2026-01-01" }],
            cache: "miss",
            backend: "python",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    const client = new SuiteClient({
      token: "test-token",
      baseUrl: "http://127.0.0.1:9",
      fetchImpl,
    });
    const document = await client.reportMetadata("DEMO_Alex");
    expect(document.person).toBe("DEMO_Alex");
    expect(document.reports).toHaveLength(1);
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe("http://127.0.0.1:9/agent/execute");
    expect(calls[0].init.signal).toBeInstanceOf(AbortSignal);
    const headers = calls[0].init.headers as Record<string, string>;
    expect(headers["X-DNA-Token"]).toBe("test-token");
    const body = JSON.parse(String(calls[0].init.body));
    expect(body.command).toBe("reports.metadata");
    expect(body.arguments.person).toBe("DEMO_Alex");
  });

  test("surfaces command errors", async () => {
    const fetchImpl = (async () =>
      new Response(JSON.stringify({ error: "Invalid local session.", code: "FORBIDDEN" }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      })) as typeof fetch;
    const client = new SuiteClient({ token: "x", fetchImpl });
    await expect(client.ask("DEMO_Alex", "hello")).rejects.toThrow("Invalid local session.");
  });

  function responseClient(body: BodyInit, status = 200): SuiteClient {
    const fetchImpl = (async () => new Response(body, { status })) as typeof fetch;
    return new SuiteClient({ token: "synthetic", fetchImpl });
  }

  test("reports HTTP errors with non-JSON bodies on both command endpoints", async () => {
    await expect(responseClient("<html>Unavailable</html>", 503).sampleCreate())
      .rejects.toThrow("HTTP 503");
    await expect(responseClient("<html>Unavailable</html>", 502).streamReport("DEMO_Alex", "hello", () => {}))
      .rejects.toThrow("HTTP 502");
  });

  test("rejects explicit command failures without an error message", async () => {
    await expect(responseClient('{"ok":false,"result":{"unexpected":true}}').sampleCreate())
      .rejects.toThrow("Command failed");
  });

  test("rejects malformed success responses while allowing a null result", async () => {
    for (const body of ["null", "{}", "no JSON"]) {
      await expect(responseClient(body).sampleCreate()).rejects.toThrow("Invalid local workspace response");
    }
    await expect(responseClient('{"result":null}').sampleCreate()).resolves.toBeNull();
  });

  test("keeps all report responses scoped to the requested profile", async () => {
    const person = "DEMO_Alex";
    const other = "DEMO_Robin";
    const source = { person, job: "job-1", task: "demo" };
    const unrelated = { ...source, person: other };
    const replies = {
      "reports.metadata": { person, reports: [source] },
      "reports.ask": { person, question: "hello", answer: "demo", sources: [source] },
      "reports.search": { person, sources: [source], hits: [source] },
    };
    const client = new SuiteClient({ transport: async (command) => replies[command as keyof typeof replies] });
    await expect(client.reportMetadata(person)).resolves.toMatchObject({ person });
    await expect(client.ask(person, "hello")).resolves.toMatchObject({ person });
    await expect(client.search(person, "demo")).resolves.toMatchObject({ hits: [source] });

    replies["reports.metadata"] = { person: other, reports: [unrelated] };
    replies["reports.ask"].sources = [unrelated];
    replies["reports.search"].hits = [unrelated];
    await expect(client.reportMetadata(person)).rejects.toThrow("Invalid profile report response");
    await expect(client.ask(person, "hello")).rejects.toThrow("Invalid profile report response");
    await expect(client.search(person, "demo")).rejects.toThrow("Invalid profile report response");
  });

  test("ignores blank CRLF frames and trailing whitespace", async () => {
    const events: string[] = [];
    await responseClient('  \r\n{"event":"done"}\r\n\t').streamReport("DEMO_Alex", "hello", (event) => {
      events.push(event.event);
    });
    expect(events).toEqual(["done"]);
  });

  test("rejects malformed report events before notifying the caller", async () => {
    for (const line of ['null', '{}', '{"event":42}', '{broken']) {
      const events: string[] = [];
      await expect(responseClient(line + "\n").streamReport("DEMO_Alex", "hello", (event) => events.push(event.event)))
        .rejects.toThrow("Invalid local report event");
      expect(events).toEqual([]);
    }
  });

  test("validates events from the desktop bridge and legacy fallback", async () => {
    const mismatched = { event: "done", sources: [{ person: "DEMO_Robin", job: "1", task: "summary" }] };
    const fromBridge = new SuiteClient({
      transport: async () => { throw new Error("No legacy transport expected"); },
      reportTransport: async (_args, emit) => { emit(mismatched); emit({ event: "done" }); },
    });
    const fromLegacy = new SuiteClient({ transport: async () => ({ events: [mismatched] }) });
    for (const client of [fromBridge, fromLegacy]) {
      const events: string[] = [];
      await expect(client.streamReport("DEMO_Alex", "hello", (event) => events.push(event.event)))
        .rejects.toThrow("Invalid local report event");
      expect(events).toEqual([]);
    }
  });

  test("rejects an invalid legacy stream envelope", async () => {
    const client = new SuiteClient({ transport: async () => ({ events: "invalid" }) });
    await expect(client.streamReport("DEMO_Alex", "hello", () => {}))
      .rejects.toThrow("Invalid local report stream");
  });

  test("delivers an incremental report event before the response closes", async () => {
    const encoder = new TextEncoder();
    let body: ReadableStreamDefaultController<Uint8Array>;
    const stream = new ReadableStream<Uint8Array>({ start(controller) { body = controller; } });
    const fetchImpl = (async (_url: string | URL | Request, init?: RequestInit) => {
      expect(init?.headers).toMatchObject({ "X-DNA-Token": "test-token" });
      expect(init?.cache).toBe("no-store");
      return new Response(stream);
    }) as typeof fetch;
    const client = new SuiteClient({ token: "test-token", fetchImpl });
    const events: string[] = [];
    let received!: () => void;
    const first = new Promise<void>((resolve) => { received = resolve; });
    const complete = client.streamReport("DEMO_Alex", "hello", (event) => {
      events.push(event.event);
      received();
    });
    body!.enqueue(encoder.encode('{"event":"tok'));
    body!.enqueue(encoder.encode('en","text":"Hello"}\n'));
    await first;
    expect(events).toEqual(["token"]);
    body!.enqueue(encoder.encode('{"event":"done"}\n'));
    body!.close();
    await complete;
    expect(events).toEqual(["token", "done"]);
  });

  test("times out a report stream that stops yielding data", async () => {
    let expire: (() => void) | undefined;
    const set = globalThis.setTimeout;
    const timers = spyOn(globalThis, "setTimeout").mockImplementation((callback, delay, ...args) => {
      if (delay === 125_000) {
        expire = () => callback(...args);
      }
      return set(callback, delay, ...args);
    });
    const fetchImpl = (async (_url: string | URL | Request, init?: RequestInit) => {
      const signal = init?.signal;
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          signal?.addEventListener("abort", () => controller.error(signal.reason), { once: true });
          controller.enqueue(new TextEncoder().encode('{"event":"token","text":"Starting"}\n'));
        },
      });
      return new Response(stream);
    }) as typeof fetch;
    const client = new SuiteClient({ token: "test-token", fetchImpl });
    try {
      const response = client.streamReport("DEMO_Alex", "hello", (event) => {
        expect(event.event).toBe("token");
        expire?.();
      });
      await expect(response).rejects.toThrow("Local report stream timed out");
    } finally {
      timers.mockRestore();
    }
  });

  test("uses the Tauri bridge transport instead of fetch", async () => {
    const seen: Array<Record<string, unknown>> = [];
    const invoke = async (cmd: string, args?: Record<string, unknown>) => {
      seen.push({ cmd, ...(args || {}) });
      expect(cmd).toBe("suite_execute");
      return {
        person: "DEMO_Alex",
        reports: [],
        cache: "miss",
      };
    };
    const client = new SuiteClient({ transport: tauriExecuteTransport(invoke) });
    const document = await client.reportMetadata("DEMO_Alex");
    expect(document.person).toBe("DEMO_Alex");
    expect(seen).toEqual([
      {
        cmd: "suite_execute",
        command: "reports.metadata",
        arguments: { person: "DEMO_Alex" },
      },
    ]);
  });

  test("posts sample.create and ai.status without arguments", async () => {
    const commands: string[] = [];
    const fetchImpl = (async (_url: string | URL | Request, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body || "{}"));
      commands.push(body.command);
      return new Response(JSON.stringify({ result: { ok: true, installed: false } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;
    const client = new SuiteClient({ token: "test-token", fetchImpl });
    await client.sampleCreate();
    await client.aiStatus();
    await client.aiStop();
    expect(commands).toEqual(["sample.create", "ai.status", "ai.stop"]);
  });
});
