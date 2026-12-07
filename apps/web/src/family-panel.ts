import { el } from "./dom";
import { inheritancePanel } from "./family-inheritance";
import { familyRoutes, fillFamilySelect, type FamilyRoute } from "./family-routes";
import { actionButton, labeledInput, profilePanel, statusLine, type PanelContext, type ProfilePerson } from "./profile-panels";

type Link = { a: string; b: string; kind: string; note?: string };
type Family = { people: ProfilePerson[]; links: Link[]; routes?: FamilyRoute[] };
const ROLES: Record<string, string> = {
  mother: "Mother of", father: "Father of", parent: "Parent of", partner: "Partner",
  brother: "Brother of", sister: "Sister of", sibling: "Sibling of",
  halfbrother: "Half-brother of", halfsister: "Half-sister of",
  stepfather: "Stepfather of", stepmother: "Stepmother of",
  stepbrother: "Stepbrother of", stepsister: "Stepsister of",
};

export function familyPanel(context: PanelContext) {
  const { panel, fields } = profilePanel("Family tree");
  const list = el("ul", { className: "report-list" });
  const status = statusLine();
  const personFrom = el("select", { required: "" });
  const personTo = el("select", { required: "" });
  const role = el("select", { required: "" }, [
    el("option", { value: "", label: "Relationship" }),
    ...Object.entries(ROLES).map(([value, label]) => el("option", { value, label })),
  ]);
  const note = el("input", { type: "text", maxlength: "400" });
  const linkButton = el("button", { type: "submit", label: "Link", disabled: "" });
  const form = el("form", { className: "workflow-inputs" }, [
    labeledInput("Person / profile", personFrom), labeledInput("Comparison profile", personTo),
    labeledInput("Relationship", role), labeledInput("Note", note),
    linkButton,
  ]);
  const newProfile = el("input", { type: "text", required: "", maxlength: "160" });
  const create = el("button", { type: "submit", label: "Create an empty profile", disabled: "" });
  const hypothesis = el("form", { className: "workflow-inputs" }, [
    labeledInput("Profile name:", newProfile), create,
  ]);
  const relationDetails = el("details", {}, [el("summary", { label: "Relationship" }), form, hypothesis]);
  let graph: Family | undefined;
  const nameFor = (id: string) => {
    const person = graph?.people.find((entry) => entry.id === id);
    return person?.label || person?.name || id;
  };

  const routes = familyRoutes(context, nameFor, load);
  const inheritance = inheritancePanel(context);

  function syncLink(): void {
    const same = !!personFrom.value && personFrom.value === personTo.value;
    linkButton.disabled = same || !personFrom.value || !personTo.value || !role.value;
    status.replaceChildren(...(same ? [el("span", { label: "Select two different profiles." })] : []));
    context.localize(status);
  }

  function syncCreate(): void {
    create.disabled = !newProfile.value.trim();
  }

  function render(): void {
    const focus = context.person();
    list.replaceChildren();
    for (const link of graph?.links ?? []) {
      if (link.a !== focus && link.b !== focus) continue;
      const remove = actionButton("Remove", () => {
        if (!window.confirm(`${context.t("Remove")} · ${nameFor(link.a)} → ${nameFor(link.b)}?`)) return;
        void context.guard(async () => {
          await context.client.execute("family.unlink", { a: link.a, b: link.b, kind: link.kind });
          await load();
        });
      });
      list.append(el("li", {}, [
        el("span", {}, [el("bdi", { text: nameFor(link.a) }), " · ",
          el("span", { label: ROLES[link.kind] ?? link.kind }), " · ", el("bdi", { text: nameFor(link.b) })]),
        ...(link.note ? [el("bdi", { className: "muted", text: link.note })] : []),
        remove,
      ]));
    }
    if (graph && !list.childElementCount) list.append(el("li", { label: "No results yet." }));
    context.localize(panel);
  }
  async function load(): Promise<void> {
    graph = await context.client.execute<Family>("family.read");
    fillFamilySelect(personFrom, graph.people);
    fillFamilySelect(personTo, graph.people, context.person());
    syncLink();
    routes.update(graph.people, graph.routes ?? []);
    inheritance.update(graph.people);
    render();
  }
  const refresh = actionButton("Refresh view", () => void context.guard(load));
  form.addEventListener("input", syncLink);
  newProfile.addEventListener("input", syncCreate);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (linkButton.disabled) return;
    void context.guard(async () => {
      await context.client.execute("family.link", { a: personFrom.value, b: personTo.value, kind: role.value, note: note.value.trim() });
      note.value = "";
      await load();
      status.textContent = context.t("Saved for this workspace.");
    });
  });
  hypothesis.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!newProfile.value.trim()) return;
    void context.guard(async () => {
      await context.client.execute("family.hypothesis", { label: newProfile.value.trim() });
      newProfile.value = "";
      syncCreate();
      await context.profilesChanged();
      await load();
    });
  });
  fields.append(refresh, el("p", { className: "muted", label: "Documented family relationships" }),
    list, relationDetails, status, routes.fields, inheritance.fields);
  return {
    panel, fields, load, refreshLabels: inheritance.refreshLabels,
    reset() {
      graph = undefined;
      routes.reset();
      inheritance.reset();
      personFrom.replaceChildren();
      personTo.replaceChildren();
      role.value = "";
      note.value = "";
      newProfile.value = "";
      syncLink();
      syncCreate();
      render();
    },
  };
}
