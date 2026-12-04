import { test, expect } from "bun:test";
import { readFileSync } from "node:fs";
import { JSONC } from "bun";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { checkLocks, checkInstalled } from "./lock-contract.mjs";

const read = (name) => JSON.parse(readFileSync(new URL(name, import.meta.url), "utf8"));
const manifest = read("package.json");
const npm = read("package-lock.json");
const bun = JSONC.parse(readFileSync(new URL("bun.lock", import.meta.url), "utf8"));

test("migrated locks retain versions, SRI hashes and applied security overrides", () => {
  expect(checkInstalled(checkLocks(manifest, npm, bun))).toBeGreaterThan(0);
});

test("a changed package integrity or version fails closed", () => {
  for (const field of [0, 3]) {
    const changed = structuredClone(bun);
    const first = Object.values(changed.packages)[0];
    first[field] = field === 0 ? "unexpected-package@0.0.0" : "sha512-wrong";
    expect(() => checkLocks(manifest, npm, changed)).toThrow();
  }
});

test("missing and additional locked packages are rejected", () => {
  const changed = structuredClone(bun);
  delete changed.packages[Object.keys(changed.packages)[0]];
  expect(() => checkLocks(manifest, npm, changed)).toThrow();
  const extra = structuredClone(bun);
  extra.packages.extra = ["unexpected-package@0.0.0", "", {}, "sha512-wrong"];
  expect(() => checkLocks(manifest, npm, extra)).toThrow();
});

test("root dependencies and nested security rules must match", () => {
  const changed = structuredClone(bun);
  changed.workspaces[""].devDependencies.eslint = "0.0.0";
  expect(() => checkLocks(manifest, npm, changed)).toThrow();
  changed.workspaces[""].devDependencies.eslint = manifest.devDependencies.eslint;
  changed.overrides.eslint.minimatch = "0.0.0";
  expect(() => checkLocks(manifest, npm, changed)).toThrow();
});

test("smol must not silently run under the Node fallback", () => {
  const result = spawnSync(
    process.execPath,
    [fileURLToPath(new URL("check.mjs", import.meta.url)), "--smol"],
    {
      encoding: "utf8",
      env: { ...process.env, DNA_QUALITY_RUNTIME: "node" },
    }
  );
  expect(result.status).not.toBe(0);
  expect(result.stderr).toContain("smol quality mode requires supported Bun");
});
