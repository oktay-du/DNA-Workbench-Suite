import { test, expect } from "bun:test";
import { createRequire } from "node:module";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import os from "node:os";
import { checkFormatting } from "./format-check.mjs";

const prettier = createRequire(import.meta.url)("prettier");
const config = readFileSync(new URL("../../.prettierrc.json", import.meta.url), "utf8");
function temporary(base = os.tmpdir()) {
  mkdirSync(base, { recursive: true });
  const folder = mkdtempSync(path.join(base, "dna-format-contract-"));
  writeFileSync(path.join(folder, ".prettierrc.json"), config);
  return {
    folder,
    cleanup() {
      const target = realpathSync(folder);
      if (
        path.dirname(target) !== realpathSync(base) ||
        !path.basename(target).startsWith("dna-format-contract-")
      )
        throw Error("Refusing cleanup outside the formatter fixture directory");
      rmSync(target, { recursive: true, force: true });
    },
  };
}

test("native and legacy formatters agree on JS, CSS, embedded HTML and Unicode without writes", async () => {
  const fixture = temporary();
  try {
    const samples = {
      "space Türkçe.js": 'const list=["日本語","العربية",1];\r\n',
      "embedded.html":
        "<!doctype html><html><head><style>a{color:red}</style></head><body><span>A</span> <span>B</span><script>const x={value:1};</script></body></html>",
      "style.css": ":root{--accent:#fff}a{color:var(--accent);width:calc(100% - 2px)}",
      "module.mjs": "export const value=(x)=>({first:x,second:`value ${x}`});",
      "bundle.min.js": "const x={value:1};",
    };
    const files = Object.keys(samples).map((name) => path.join(fixture.folder, name));
    files.forEach((file) => writeFileSync(file, samples[path.basename(file)]));
    const legacy = await checkFormatting(files, { native: false });
    expect(await checkFormatting(files)).toEqual(legacy);
    expect(legacy).toEqual(files);
    for (const file of files) {
      const original = samples[path.basename(file)];
      expect(readFileSync(file, "utf8")).toBe(original);
      const options = await prettier.resolveConfig(file);
      const expected = await prettier.format(original, { ...options, filepath: file });
      const native = spawnSync(process.execPath, ["fmt", "--no-script", "--stdin-filepath", file], {
        input: original,
        encoding: "utf8",
      });
      expect(native.status).toBe(0);
      expect(native.stdout).toBe(expected);
      writeFileSync(file, expected);
    }
    expect(await checkFormatting(files)).toEqual([]);
  } finally {
    fixture.cleanup();
  }
});

test("ignored files still receive the explicit-file formatting gate", async () => {
  const base = fileURLToPath(new URL("../../quality-reports/", import.meta.url));
  const fixture = temporary(base);
  try {
    const file = path.join(fixture.folder, "ignored.js");
    writeFileSync(file, "const x={bad:1};");
    expect(await checkFormatting([file])).toEqual([file]);
    expect(await checkFormatting([file], { native: false })).toEqual([file]);
  } finally {
    fixture.cleanup();
  }
});

test("invalid syntax fails the check rather than accepting a clean report", async () => {
  const fixture = temporary();
  try {
    const file = path.join(fixture.folder, "invalid.js");
    writeFileSync(file, "const broken = {");
    await expect(checkFormatting([file])).rejects.toThrow();
    await expect(checkFormatting([file], { native: false })).rejects.toThrow();
    expect(readFileSync(file, "utf8")).toBe("const broken = {");
  } finally {
    fixture.cleanup();
  }
});

test("an empty explicit input list does not invoke a whole-project formatter", async () => {
  expect(await checkFormatting([])).toEqual([]);
  expect(await checkFormatting([], { native: false })).toEqual([]);
});
