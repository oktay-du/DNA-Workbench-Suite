import { test, expect } from "bun:test";
import { mkdtempSync, mkdirSync, writeFileSync, rmSync, realpathSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { duplicates } from "./duplicate-scan.mjs";

function cleanup(folder) {
  const target = realpathSync(folder);
  if (
    path.dirname(target) !== realpathSync(os.tmpdir()) ||
    !path.basename(target).startsWith("dna-duplicate-")
  )
    throw Error("Refusing cleanup outside this test's temporary directory");
  rmSync(target, { recursive: true, force: true });
}

test("real native scanner retains duplicate thresholds and ignores test fixtures", () => {
  const folder = mkdtempSync(path.join(os.tmpdir(), "dna-duplicate-contract-"));
  try {
    const source = path.join(folder, "source");
    mkdirSync(source);
    const content =
      "def repeated(value):\n" +
      Array.from({ length: 40 }, (_, n) => `    step_${n} = value + ${n}`).join("\n") +
      "\n    return step_39\n";
    writeFileSync(path.join(source, "one.py"), content);
    writeFileSync(path.join(source, "two.py"), content);
    const duplicate = duplicates(source, path.join(folder, "duplicated"));
    expect(duplicate.statistics.total.clones).toBeGreaterThan(0);
    rmSync(path.join(source, "two.py"));
    writeFileSync(path.join(source, "test_two.py"), content);
    expect(duplicates(source, path.join(folder, "ignored")).statistics.total.clones).toBe(0);
  } finally {
    cleanup(folder);
  }
});

test("failed, signalled or unavailable scanners cannot accept a stale report", () => {
  const folder = mkdtempSync(path.join(os.tmpdir(), "dna-duplicate-failure-"));
  try {
    for (const result of [
      { status: 1, stderr: "failed" },
      { status: null, signal: "SIGTERM" },
      { status: 0, error: new Error("Missing binary") },
    ]) {
      writeFileSync(
        path.join(folder, "jscpd-report.json"),
        '{"statistics":{"total":{"clones":0}}}'
      );
      expect(() => duplicates(folder, folder, () => result)).toThrow();
    }
    writeFileSync(path.join(folder, "jscpd-report.json"), '{"statistics":{"total":{"clones":0}}}');
    expect(() => duplicates(folder, folder, () => ({ status: 0 }))).toThrow();
    expect(() =>
      duplicates(folder, folder, () => {
        throw new Error("Unsupported platform");
      })
    ).toThrow("Unsupported platform");
  } finally {
    cleanup(folder);
  }
});
