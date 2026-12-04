import { createRequire } from "node:module";
import { readFileSync, rmSync } from "node:fs";
import path from "node:path";

const { runJscpd } = createRequire(import.meta.url)("jscpd");

export function duplicates(folder, target, runner = runJscpd) {
  const report = path.join(target, "jscpd-report.json");
  rmSync(report, { force: true });
  const result = runner(
    [
      folder,
      "--format",
      "python,javascript,csharp",
      "--min-lines",
      "12",
      "--min-tokens",
      "100",
      "--reporters",
      "json",
      "--output",
      target,
      "--ignore",
      "**/test_*.py,**/WebView2/**,**/bin/**,**/obj/**",
    ],
    { encoding: "utf8", env: { ...process.env, NO_COLOR: "1" } }
  );
  if (result.error) throw result.error;
  if (result.signal || result.status !== 0)
    throw Error("Duplicate scanner failed: " + (result.signal || result.stderr || result.status));
  return JSON.parse(readFileSync(report, "utf8"));
}
