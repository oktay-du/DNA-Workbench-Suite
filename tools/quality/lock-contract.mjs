import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { JSONC } from "bun";

const root = fileURLToPath(new URL("./", import.meta.url));
const read = (file) => JSON.parse(readFileSync(file, "utf8"));
const canonical = (value) => {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.keys(value)
        .sort()
        .map((key) => [key, canonical(value[key])])
    );
  return value;
};

export function checkLocks(manifest, npm, bun) {
  assert.equal(npm.lockfileVersion, 3, "Review a changed npm lockfile format");
  assert.equal(bun.lockfileVersion, 3, "Review a changed Bun lockfile format");
  for (const kind of ["dependencies", "devDependencies", "optionalDependencies"]) {
    assert.deepEqual(
      bun.workspaces[""][kind] || {},
      manifest[kind] || {},
      "Bun root dependency drift"
    );
    assert.deepEqual(
      npm.packages[""][kind] || {},
      manifest[kind] || {},
      "npm root dependency drift"
    );
  }
  assert.deepEqual(bun.overrides, manifest.overrides, "Security override drift");
  const expected = new Map();
  for (const [location, item] of Object.entries(npm.packages)) {
    if (!location) continue;
    const name = item.name || location.split("node_modules/").at(-1);
    assert.ok(item.integrity?.startsWith("sha512-"), "Review non-registry dependency integrity");
    const id = `${name}@${item.version}`;
    const previous = expected.get(id);
    if (previous)
      assert.equal(previous.integrity, item.integrity, "Conflicting npm package integrity");
    expected.set(id, {
      integrity: item.integrity,
      optional: item.optional === true && (!previous || previous.optional),
    });
  }
  const actual = new Map();
  for (const item of Object.values(bun.packages)) {
    assert.equal(typeof item[0], "string");
    assert.ok(item.at(-1)?.startsWith("sha512-"), "Missing Bun package integrity");
    if (actual.has(item[0]))
      assert.equal(actual.get(item[0]), item.at(-1), "Conflicting Bun package integrity");
    actual.set(item[0], item.at(-1));
  }
  assert.deepEqual(
    canonical(Object.fromEntries(actual)),
    canonical(Object.fromEntries([...expected].map(([name, data]) => [name, data.integrity]))),
    "Locked package/version/integrity drift"
  );
  return expected;
}

export function checkInstalled(expected, base = root) {
  const installed = new Set();
  function walk(folder) {
    if (!existsSync(folder)) return;
    for (const entry of readdirSync(folder, { withFileTypes: true })) {
      if (entry.name.startsWith(".") || (!entry.isDirectory() && !entry.isSymbolicLink())) continue;
      const location = path.join(folder, entry.name);
      if (entry.name.startsWith("@")) {
        walk(location);
        continue;
      }
      const data = read(path.join(location, "package.json"));
      installed.add(`${data.name}@${data.version}`);
      walk(path.join(location, "node_modules"));
    }
  }
  walk(path.join(base, "node_modules"));
  for (const id of installed) assert.ok(expected.has(id), `Unlocked installed package: ${id}`);
  for (const [id, data] of expected)
    assert.ok(data.optional || installed.has(id), `Missing required package: ${id}`);
  for (const parent of ["eslint", "@eslint/config-array"]) {
    const require = createRequire(path.join(base, "node_modules", parent, "package.json"));
    const resolved = require.resolve("minimatch/package.json");
    assert.ok(
      !path.relative(base, resolved).startsWith(".."),
      "Override resolved outside this install"
    );
    assert.equal(read(resolved).version, "11.0.10", `${parent} security override not applied`);
  }
  return installed.size;
}

if (import.meta.main) {
  const expected = checkLocks(
    read(path.join(root, "package.json")),
    read(path.join(root, "package-lock.json")),
    JSONC.parse(readFileSync(path.join(root, "bun.lock"), "utf8"))
  );
  console.log(
    `Bun/npm lock and installed inventory contracts passed: ${checkInstalled(expected)} package versions`
  );
}
