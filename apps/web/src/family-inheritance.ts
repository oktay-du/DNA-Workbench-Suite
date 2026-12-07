import { el } from "./dom";
import { fillFamilySelect } from "./family-routes";
import { labeledInput, statusLine, type PanelContext, type ProfilePerson } from "./profile-panels";

type Call = {
  alleles: string[]; source: string; sha256: string; sample: string; DP: number; GQ: number;
};
type Locus = { status: string; alleles?: string[]; evidence?: Call[] };
type Calculation = {
  parent_a: Locus; parent_b: Locus; child?: Locus; scope: string;
  child_genotypes?: Record<string, number>;
  possible_transmissions?: Array<{ from_a: string; from_b: string }>;
  transmission_note?: string;
};

export function inheritancePanel(context: PanelContext) {
  const fields = el("details", {}, [el("summary", { label: "Genotypes of possible children" })]);
  const parentA = el("select", { required: "" });
  const parentB = el("select", { required: "" });
  const child = el("select");
  const build = el("select", {}, ["GRCh38", "GRCh37"].map((name) => el("option", { value: name, text: name })));
  const chrom = el("input", { type: "number", min: "1", max: "22", step: "1", value: "1", required: "" });
  const position = el("input", { type: "number", min: "1", max: String(Number.MAX_SAFE_INTEGER), step: "1", required: "" });
  const result = el("div", { className: "workflow-inputs", "aria-live": "polite" });
  const status = statusLine();
  const form = el("form", { className: "workflow-inputs" }, [
    el("div", { className: "family-fields" }, [
      labeledInput("Parent profile A", parentA), labeledInput("Parent profile B", parentB),
      labeledInput("Existing child (optional)", child), labeledInput("Reference build", build),
      labeledInput("Chromosome 1–22", chrom), labeledInput("Position", position),
    ]),
    el("button", { type: "submit", label: "Calculate inheritance" }),
  ]);
  fields.append(el("p", { className: "muted", label: "Calculation from two QC-occupied genotypes at the same autosomal position, also applicable to unrelated partners." }),
    form, status, result);

  function refreshLabels(): void {
    const format = new Intl.NumberFormat(document.documentElement.lang || "en", {
      style: "percent", maximumFractionDigits: 2,
    });
    for (const node of result.querySelectorAll<HTMLElement>("[data-probability]")) {
      node.textContent = format.format(Number(node.dataset.probability));
    }
  }
  function renderLocus(heading: string, locus: Locus): HTMLElement {
    const group = el("section", {}, [
      el("h4", { label: heading }), el("p", { label: locus.status }),
    ]);
    if (locus.alleles) group.append(el("bdi", { text: locus.alleles.join("/") }));
    if (!locus.evidence?.length) return group;
    const sources = el("details", {}, [el("summary", { label: "Source files" })]);
    const list = el("ul", { className: "report-list" });
    for (const call of locus.evidence) {
      list.append(el("li", {}, [
        el("bdi", { text: call.source }), " · ", el("bdi", { text: call.sample }),
        " · ", el("bdi", { text: call.alleles.join("/") }),
        el("div", { className: "muted" }, [el("bdi", { text: `DP ${call.DP} · GQ ${call.GQ}` })]),
        el("bdi", { className: "muted", text: call.sha256 }),
      ]));
    }
    sources.append(list);
    group.append(sources);
    return group;
  }

  function render(calculation: Calculation, coordinate: string): void {
    result.replaceChildren(
      el("strong", {}, [el("bdi", { text: coordinate })]),
      el("div", { className: "family-fields" }, [
        renderLocus("Parent profile A", calculation.parent_a), renderLocus("Parent profile B", calculation.parent_b),
        ...(calculation.child ? [renderLocus("Existing child (optional)", calculation.child)] : []),
      ]),
      el("p", { className: "muted", label: calculation.scope }),
    );
    if (calculation.child_genotypes) {
      const genotypes = el("ul", { className: "report-list" });
      for (const [genotype, probability] of Object.entries(calculation.child_genotypes)) {
        genotypes.append(el("li", {}, [el("bdi", { text: genotype }), " · ", el("bdi", { "data-probability": String(probability) })]));
      }
      result.append(genotypes);
    }
    if (calculation.possible_transmissions) {
      const transmissions = el("ul", { className: "report-list" });
      for (const entry of calculation.possible_transmissions) {
        transmissions.append(el("li", {}, [
          el("span", { label: "Parent profile A" }), " · ", el("bdi", { text: entry.from_a }), " / ",
          el("span", { label: "Parent profile B" }), " · ", el("bdi", { text: entry.from_b }),
        ]));
      }
      if (!calculation.possible_transmissions.length) {
        transmissions.append(el("li", { label: "No possible transmission at this position." }));
      }
      result.append(el("p", { className: "muted", label: calculation.transmission_note ?? "" }), transmissions);
    }
    context.localize(result);
    refreshLabels();
  }

  form.addEventListener("input", () => { status.replaceChildren(); result.replaceChildren(); });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const a = parentA.value, b = parentB.value, childId = child.value;
    if (!a || !b || a === b || childId === a || childId === b) {
      status.replaceChildren(el("span", { label: "Every step requires a different person." }));
      context.localize(status);
      return;
    }
    const chromosome = chrom.valueAsNumber, pos = position.valueAsNumber;
    if (!Number.isSafeInteger(chromosome) || chromosome < 1 || chromosome > 22 || !Number.isSafeInteger(pos) || pos < 1) return;
    const reference = build.value;
    void context.guard(async () => {
      result.replaceChildren();
      const calculation = await context.client.execute<Calculation>("family.calculate", {
        a, b, ...(childId ? { child: childId } : {}), build: reference, chrom: String(chromosome), pos,
      });
      render(calculation, `${reference} · ${chromosome}:${pos}`);
    });
  });

  return {
    fields, refreshLabels,
    update(people: ProfilePerson[]) {
      const before = [parentA.value, parentB.value, child.value];
      fillFamilySelect(parentA, people, context.person());
      fillFamilySelect(parentB, people);
      fillFamilySelect(child, people);
      if ([parentA.value, parentB.value, child.value].some((value, index) => value !== before[index])) {
        status.replaceChildren();
        result.replaceChildren();
      }
    },
    reset() {
      form.reset();
      for (const select of [parentA, parentB, child]) select.replaceChildren();
      status.replaceChildren();
      result.replaceChildren();
    },
  };
}
