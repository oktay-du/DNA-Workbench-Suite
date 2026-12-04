import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const requested = process.argv.includes("--bun")
  ? "bun"
  : process.env.DNA_QUALITY_RUNTIME || "auto";
if (!["auto", "node", "bun"].includes(requested)) {
  throw Error("DNA_QUALITY_RUNTIME must be auto, node or bun");
}
const probe = requested === "node" ? null : spawnSync("bun", ["--version"], { encoding: "utf8" });
const version = probe?.status === 0 ? probe.stdout.trim().match(/^(\d+)\.(\d+)\.(\d+)$/) : null;
const supported =
  version &&
  (Number(version[1]) > 1 ||
    (Number(version[1]) === 1 &&
      (Number(version[2]) > 4 || (Number(version[2]) === 4 && Number(version[3]) >= 5))));
if (requested === "bun" && !supported) {
  throw Error("The Bun quality runner requires Bun 1.4.5 or newer");
}
const runtime = supported ? "bun" : process.versions.bun ? "node" : process.execPath;
const smol = process.argv.includes("--smol");
if (smol && !supported) throw Error("The smol quality mode requires supported Bun");
console.log(`Quality runtime: ${supported ? "Bun " + version[0] : "Node"}${smol ? " (smol)" : ""}`);
const args = [fileURLToPath(new URL("./run.mjs", import.meta.url))];
if (smol) args.unshift("--smol");
const result = spawnSync(runtime, args, {
  stdio: "inherit",
  env: process.env,
});
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
