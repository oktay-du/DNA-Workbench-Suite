import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import vm from "node:vm";

// Run the actual application functions with synthetic state and a minimal DOM.
const require = createRequire(import.meta.url);
const source = readFileSync(new URL("../../DNA_Software/Launcher/app.js", import.meta.url), "utf8");
const ast = require("espree").parse(source, { ecmaVersion: "latest", range: true });
const names = new Set(["qualityPage", "latestQualityJob", "renderLocalJobs", "jobsPageDetail"]);
const code = ast.body
  .filter((node) => node.type === "FunctionDeclaration" && names.has(node.id.name))
  .map((node) => source.slice(...node.range))
  .join("\n");
const nodes = new Map();
const main = { append() {} };
let selected,
  tableReplaced = false,
  refocusedJob,
  reportRequests = 0;
const report = {
  dataset: { reportKey: "older-profile/older-job" },
  remove() {
    throw Error("Report was removed during polling");
  },
};
nodes.set("main", main);
nodes.set("job-detail", report);
nodes.set("local-jobs-table", {
  replaceWith() {
    tableReplaced = true;
  },
});
const context = vm.createContext({
  qualitySelection: { person: "older-profile", job: "older-job" },
  qualityView: "report",
  state: { jobs: [{ task: "multiqc", status: "Complete", job: "newest-job" }] },
  currentPerson: () => "current-profile",
  header() {},
  routeName: (x) => x,
  t: (x) => x,
  button: () => ({
    dataset: {},
    focus(options) {
      assert.equal(options.preventScroll, true);
      refocusedJob = this.dataset.jobKey;
    },
  }),
  el: () => ({ append() {} }),
  $: (id) => nodes.get(id),
  document: {
    activeElement: { dataset: { jobKey: "current-profile/running-job" } },
    documentElement: { classList: { add() {} } },
    getElementById: (id) => nodes.get(id),
  },
  qualityReportFrame: (person, job) => {
    selected = { person, job };
    return {};
  },
  renderEpoch: 0,
  route: "jobs",
  activeJob: "older-job",
  activeJobOwner: "older-profile",
  jobDetailRequest: 0,
  jobTimer: null,
  table(columns, rows) {
    const detail = columns.at(-1)[1];
    rows.forEach(detail);
    return {};
  },
  clearTimeout() {},
  setTimeout: () => 1,
  api: async (path) => {
    if (path !== "/suite/all-jobs") {
      reportRequests++;
      throw Error("Completed report was fetched again");
    }
    return {
      jobs: [
        { person: "older-profile", job: "older-job", status: "Complete" },
        { person: "current-profile", job: "running-job", status: "Running" },
      ],
    };
  },
});
vm.runInContext(code, context);
await context.qualityPage();
assert.deepEqual(selected, { person: "older-profile", job: "older-job" });
context.qualitySelection = null;
await context.qualityPage();
assert.deepEqual(selected, { person: "current-profile", job: "newest-job" });
context.header = () => {
  throw Error("Polling cleared the page");
};
await context.renderLocalJobs(true);
assert.equal(tableReplaced, true);
assert.equal(reportRequests, 0);
assert.equal(nodes.get("job-detail"), report);
assert.equal(refocusedJob, "current-profile/running-job");
report.remove = () => nodes.delete("job-detail");
context.empty = () => ({});
context.api = async () => ({ jobs: [] });
await context.renderLocalJobs(true);
assert.equal(nodes.has("job-detail"), false);
console.log("Selected MultiQC owner, mounted report polling and job keyboard focus passed.");
