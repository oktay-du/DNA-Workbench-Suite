import { el } from "./dom";
import { actionButton, labeledInput, statusLine, type PanelContext, type ProfilePerson } from "./profile-panels";

export type FamilyRoute = {
  anchor: string; target: string; relation: string; side: string; path: string; note?: string;
};

const RELATIONS: Record<string, string> = {
  cousin: "Cousin", uncle: "Uncle", aunt: "Aunt", brother: "Brother", sister: "Sister",
  halfbrother: "Half-brother", halfsister: "Half-sister", stepbrother: "Stepbrother", stepsister: "Stepsister",
};
const SIDE: Record<string, string> = { father: "Paternal side", mother: "Mother's side", unknown: "Line unknown" };

function choices(labels: Record<string, string>): HTMLOptionElement[] {
  return Object.entries(labels).map(([value, label]) => el("option", { value, label }));
}

export function fillFamilySelect(select: HTMLSelectElement, people: ProfilePerson[], preferred = ""): void {
  const selected = people.some((person) => person.id === select.value) ? select.value : preferred;
  select.replaceChildren(el("option", { value: "", label: "Select profile" }),
    ...people.map((person) => el("option", { value: person.id, text: person.label || person.name || person.id })));
  if (people.some((person) => person.id === selected)) select.value = selected;
}

export function familyPath(ids: string[], nameFor: (id: string) => string): HTMLElement {
  const path = el("bdi", { className: "family-path" });
  ids.forEach((id, i) => {
    if (i > 0) path.append(" → ");
    path.append(el("bdi", { text: nameFor(id) }));
  });
  return path;
}

type Lines = { maternal: string[]; paternal: string[]; note: string };

export function familyRoutes(context: PanelContext, nameFor: (id: string) => string, refresh: () => Promise<void>) {
  const fields = el("details", {}, [el("summary", { label: "Extended relationship paths" })]);
  const anchor = el("select", { required: "" });
  const target = el("select", { required: "" });
  const relation = el("select", {}, choices(RELATIONS));
  const side = el("select", {}, choices({ father: SIDE.father, mother: SIDE.mother }));
  const parent = el("select");
  const bridge = el("select");
  const siblingRole = el("select", {}, choices({ brother: "Parent’s brother (uncle)", sister: "Parent’s sister (aunt)" }));
  const note = el("input", { type: "text", maxlength: "400" });
  const parentFields = el("div", { className: "family-fields" }, [
    labeledInput("Family side", side), labeledInput("Parent profile on this side", parent),
  ]);
  const bridgeFields = el("div", { className: "family-fields" }, [
    labeledInput("Intermediate parent for a cousin", bridge), labeledInput("Intermediate person is", siblingRole),
  ]);
  const form = el("form", { className: "workflow-inputs" }, [
    el("div", { className: "family-fields" }, [
      labeledInput("Starting profile (e.g. me)", anchor), labeledInput("Target person is my", relation),
      labeledInput("Target profile (with DNA if applicable)", target),
    ]),
    parentFields, bridgeFields, labeledInput("Note", note),
    el("button", { type: "submit", label: "Save relationship path" }),
  ]);
  const routeList = el("ul", { className: "report-list" });
  const routeStatus = statusLine();
  const lineResult = el("div", { className: "workflow-inputs", "aria-live": "polite" });
  const showLines = actionButton("Update profile", () => void context.guard(async () => {
    const person = context.person();
    const lines = await context.client.execute<Lines>("family.lines", { person });
    if (person !== context.person()) return;
    const lineage = (ids: string[]) => ids.length > 1
      ? familyPath(ids, nameFor)
      : el("span", { className: "muted", label: "No results yet." });
    lineResult.replaceChildren(
      el("div", {}, [el("strong", { label: "Maternal lineage" }), " · ", lineage(lines.maternal)]),
      el("div", {}, [el("strong", { label: "Paternal lineage" }), " · ", lineage(lines.paternal)]),
      el("p", { className: "muted", label: lines.note }),
    );
    context.localize(lineResult);
  }));
  fields.append(form, routeStatus, routeList, el("h3", { label: "Profile & mother/father line" }), showLines, lineResult);
  const isCousin = () => relation.value === "cousin";
  const needsParent = () => isCousin() || ["aunt", "uncle"].includes(relation.value);

  function sync(): void {
    parentFields.hidden = !needsParent();
    parent.required = needsParent();
    bridgeFields.hidden = !isCousin();
    bridge.required = isCousin();
  }
  relation.addEventListener("change", sync);
  form.addEventListener("input", () => routeStatus.replaceChildren());
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const ids = [anchor.value, ...(needsParent() ? [parent.value] : []), ...(isCousin() ? [bridge.value] : []), target.value];
    if (ids.some((id) => !id) || new Set(ids).size !== ids.length) {
      routeStatus.replaceChildren(el("span", { label: "Every step requires a different person." }));
      context.localize(routeStatus);
      return;
    }
    void context.guard(async () => {
      await context.client.execute("family.route", {
        anchor: anchor.value, target: target.value, relation: relation.value, note: note.value.trim(),
        ...(needsParent() ? { side: side.value, parent: parent.value } : {}),
        ...(isCousin() ? { bridge: bridge.value, sibling_role: siblingRole.value } : {}),
      });
      note.value = "";
      lineResult.replaceChildren();
      await refresh();
      routeStatus.replaceChildren(el("span", { label: "Saved for this workspace." }));
      context.localize(routeStatus);
    });
  });

  return {
    fields,
    update(people: ProfilePerson[], routes: FamilyRoute[]) {
      const current = context.person();
      fillFamilySelect(anchor, people, current);
      for (const select of [target, parent, bridge]) fillFamilySelect(select, people);
      routeList.replaceChildren();
      for (const route of routes) {
        if (route.anchor !== current && route.target !== current) continue;
        let path: unknown;
        try { path = JSON.parse(route.path); } catch { continue; }
        if (!Array.isArray(path) || path.length < 2 || !path.every((id) => typeof id === "string" && id) ||
            path[0] !== route.anchor || path.at(-1) !== route.target) continue;
        routeList.append(el("li", {}, [
          el("div", {}, [el("strong", { label: RELATIONS[route.relation] ?? route.relation }), " · ",
            el("span", { label: SIDE[route.side] ?? SIDE.unknown })]),
          familyPath(path, nameFor),
          ...(route.note ? [el("bdi", { className: "muted", text: route.note })] : []),
        ]));
      }
      if (!routeList.childElementCount) routeList.append(el("li", { label: "No kinship paths have yet been stored." }));
      lineResult.replaceChildren();
      sync();
    },
    reset() {
      form.reset();
      for (const select of [anchor, target, parent, bridge]) select.replaceChildren();
      routeStatus.replaceChildren();
      routeList.replaceChildren();
      lineResult.replaceChildren();
      sync();
    },
  };
}
