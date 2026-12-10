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

const viewer = readFileSync(
  new URL("../../DNA_Software/Launcher/visual-viewer.html", import.meta.url),
  "utf8"
);
const viewerScript = viewer.match(/<script type="module">([\s\S]*?)<\/script>/)[1];
const viewUrl = "/tool-assets/jbrowse/index.html?config=%2Fvisual-run%2Ffixture%2Fconfig.json";
for (const [search, hasRoot] of [
  ["", true],
  ["?native=1", true],
  ["?native=1", false],
]) {
  const elements = new Map();
  let onLoad;
  let onDelay;
  const document = {
    createElement(tagName) {
      assert.equal(tagName, "iframe");
      return {
        style: {},
        contentDocument: { getElementById: (id) => id === "root" && hasRoot },
        addEventListener(event, callback, options) {
          assert.equal(event, "load");
          assert.equal(options.once, true);
          onLoad = callback;
        },
      };
    },
    documentElement: { dataset: {} },
    querySelector(selector) {
      if (!elements.has(selector))
        elements.set(selector, {
          append(child) {
            this.child = child;
          },
        });
      return elements.get(selector);
    },
  };
  await vm.runInNewContext(`(async () => { ${viewerScript} })()`, {
    document,
    URLSearchParams,
    setTimeout(callback) {
      onDelay = callback;
      return 1;
    },
    clearTimeout(id) {
      assert.equal(id, 1);
    },
    location: { origin: "http://127.0.0.1:8000", search },
    __RUN__: {
      tool: "jbrowse",
      version: "fixture",
      person: "Synthetic",
      id: "fixture",
      region: { chrom: "chr1", start: 1, end: 100 },
      note: "Fixture",
      view_url: viewUrl,
    },
  });
  assert.equal(document.documentElement.dataset.ready, undefined);
  assert.match(elements.get("#status").textContent, /Opening/);
  assert.equal(elements.get("#view").child.src, viewUrl);
  onDelay();
  assert.match(elements.get("#status").textContent, /taking longer/);
  onLoad();
  if (hasRoot) {
    assert.equal(document.documentElement.dataset.ready, "true");
    assert.match(elements.get("#status").textContent, /Track loading/);
  } else {
    assert.equal(document.documentElement.dataset.ready, undefined);
    assert.equal(document.documentElement.dataset.error, "JBrowse unavailable");
  }
}
console.log("JBrowse uses same-origin assets and reports delayed or failed frame loading.");

const viewerAst = require("espree").parse(viewerScript, {
  ecmaVersion: "latest",
  sourceType: "module",
  range: true,
});
const viewFunction = viewerAst.body.find(
  (node) => node.type === "FunctionDeclaration" && node.id.name === "genomeSpySpec"
);
const genomeSpy = vm.runInNewContext(
  viewerScript.slice(...viewFunction.range) + "\ngenomeSpySpec",
  {}
);
const region = { chrom: "chr1", start: 100, end: 120 };
const points = [{ pos: 25, end: 145, quality: null, score: 0, label: "Synthetic interval" }];
const intervalSpec = genomeSpy({ region, stats: { format: "bed" } }, points);
assert.equal(intervalSpec.mark.type, "rule");
assert.equal(intervalSpec.encoding.x2.field, "visibleEnd");
assert.equal(intervalSpec.data.values[0].visibleStart, 100);
assert.equal(intervalSpec.data.values[0].visibleEnd, 121);
assert.equal(intervalSpec.data.values[0].pos, 25);
assert.equal(intervalSpec.data.values[0].lastBase, 144);
assert.equal(genomeSpy({ region, stats: { format: "vcf" } }, points).mark.type, "point");
console.log("GenomeSpy keeps intersecting feature intervals visible at both view boundaries.");

const taskListener = ast.body.find(
  (node) =>
    node.type === "ExpressionStatement" &&
    node.expression.type === "CallExpression" &&
    node.expression.callee.object?.name === "window" &&
    node.expression.callee.property?.name === "addEventListener" &&
    node.expression.arguments[0]?.value === "message"
);
const pluginFrame = { isConnected: true, contentWindow: {} };
const origin = "http://127.0.0.1:8000";
const opened = [];
let onPluginMessage;
vm.runInNewContext(source.slice(...taskListener.range), {
  pluginFrame,
  location: { origin },
  openTask: (task) => opened.push(task),
  window: {
    addEventListener(_type, listener) {
      onPluginMessage = listener;
    },
  },
});
const data = { action: "suite-open-task", task: "vcf_qc" };
onPluginMessage({ origin, source: null, data });
onPluginMessage({ origin, source: pluginFrame.contentWindow, data });
pluginFrame.isConnected = false;
onPluginMessage({ origin, source: pluginFrame.contentWindow, data });
assert.deepEqual(opened, ["vcf_qc"]);
console.log("Plugin task messages require the mounted plugin frame.");
