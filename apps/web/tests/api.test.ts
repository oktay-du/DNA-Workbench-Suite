import { describe, expect, test } from "bun:test";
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
