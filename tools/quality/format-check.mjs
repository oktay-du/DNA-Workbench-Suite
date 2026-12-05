import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import path from "node:path";
import { availableParallelism } from "node:os";

const require = createRequire(import.meta.url);
const key = (file) => {
  const absolute = path.resolve(file);
  return process.platform === "win32" ? absolute.toLowerCase() : absolute;
};

function nativeFormat(flags, files) {
  const result = spawnSync(
    process.execPath,
    [
      "fmt",
      "--no-script",
      "--no-color",
      "--threads",
      String(Math.min(2, availableParallelism())),
      ...flags,
      ...files,
    ],
    {
      encoding: "utf8",
    }
  );
  if (result.error) throw result.error;
  if (result.signal || ![0, 1].includes(result.status))
    throw Error("Bun formatter failed: " + (result.signal || result.stderr || result.status));
  return result;
}

export async function checkFormatting(files, { native = Boolean(process.versions.bun) } = {}) {
  if (!files.length) return [];
  const bad = new Set();
  let fallback = files;
  if (native) {
    const listed = nativeFormat(["--list-files"], files);
    if (listed.status !== 0) throw Error("Bun formatter could not enumerate requested inputs");
    const requested = new Set(files.map(key));
    const selected = new Set(listed.stdout.split(/\r?\n/).filter(Boolean).map(key));
    for (const file of selected)
      if (!requested.has(file))
        throw Error("Bun formatter enumerated an unexpected input: " + file);
    const supported = files.filter((file) => selected.has(key(file)));
    // Native CLI ignore/minified-file rules must not weaken the previous explicit-file gate.
    fallback = files.filter((file) => !selected.has(key(file)));
    if (supported.length) {
      const result = nativeFormat(["--list-different"], supported);
      for (const file of result.stdout.split(/\r?\n/).filter(Boolean)) {
        if (!selected.has(key(file))) throw Error("Unexpected formatter diagnostic: " + file);
        bad.add(key(file));
      }
      if ((result.status === 1) !== Boolean(bad.size))
        throw Error("Bun formatter exit status and diagnostics disagree");
    }
  }
  if (fallback.length) {
    const prettier = require("prettier");
    for (const file of fallback) {
      const options = await prettier.resolveConfig(file);
      if (!(await prettier.check(readFileSync(file, "utf8"), { ...options, filepath: file })))
        bad.add(key(file));
    }
  }
  return files.filter((file) => bad.has(key(file)));
}
