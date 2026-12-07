import { el } from "./dom";
import { actionButton, labeledInput, profilePanel, statusLine, type PanelContext } from "./profile-panels";

const DETAILS = [
  ["name", "Profile name:", "text"], ["pronunciation", "Pronunciation", "text"],
  ["birth_date", "Date of birth", "date"], ["death_date", "Date of death", "date"],
  ["birth_place", "Place of birth", "text"], ["residence", "Place of residence", "text"],
  ["occupation", "Occupation", "text"], ["notes", "Personal notes", "textarea"],
] as const;

export function profileDetails(context: PanelContext) {
  const { panel, fields } = profilePanel("My profile");
  const form = el("form", { className: "workflow-inputs" });
  const details = new Map<string, HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>();
  const profilePhoto = el("img", { className: "profile-photo", alt: "", hidden: "" });
  const status = statusLine();
  const save = el("button", { type: "submit", label: "Save", disabled: "" });
  const picture = el("input", { type: "file", accept: "image/png,image/jpeg" });
  const upload = actionButton("Profile photo", () => void context.guard(async () => {
    const file = picture.files?.[0];
    const person = loadedPerson;
    if (!file || !person || person !== context.person()) return;
    if (file.size > 3 * 1024 * 1024) throw new Error("Photo limit: 3 MB");
    const data = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = reader.onabort = () => reject(new Error(context.t("Failed")));
      reader.readAsDataURL(file);
    });
    if (person !== context.person()) return;
    await context.client.execute("profile.photo", { person, data_url: data });
    if (person !== context.person()) return;
    picture.value = "";
    syncPhoto();
    await load();
    status.textContent = context.t("Saved for this workspace.");
  }));
  upload.disabled = true;
  let loadedPerson = "";
  let original: Record<string, string> = {};

  for (const [key, label, type] of DETAILS) {
    const input = type === "textarea"
      ? el("textarea", { maxlength: "10000" })
      : el("input", { type, maxlength: "10000", ...(key === "name" ? { required: "" } : {}) });
    details.set(key, input);
    form.append(labeledInput(label, input));
  }
  const chromosomes = el("select", {}, [
    el("option", { value: "" }),
    ...["Unknown", "XX", "XY", "Other"].map((value) => el("option", { value, label: value })),
  ]);
  details.set("chromosomes", chromosomes);
  form.append(labeledInput("Chromosome complement", chromosomes), save);
  fields.append(profilePhoto, form,
    el("div", { className: "workflow-inputs" }, [labeledInput("Profile photo", picture), upload]), status);

  function hasChanges(): boolean {
    return [...details].some(([key, control]) => control.value !== original[key]);
  }

  function syncSave(): void {
    save.disabled = !loadedPerson || !details.get("name")?.value.trim() || !hasChanges();
  }

  async function load(force = false): Promise<void> {
    const person = context.person();
    if (!person) return;
    const values = await context.client.execute<Record<string, unknown>>("profile.read", { person });
    if (person !== context.person()) return;
    if (force || loadedPerson !== person || !hasChanges()) {
      original = {};
      for (const [key, control] of details) {
        control.value = typeof values[key] === "string" ? values[key] : "";
        original[key] = control.value;
      }
    }
    loadedPerson = person;
    const photo = values.photo;
    if (typeof photo === "string" && /^data:image\/(png|jpeg);base64,[A-Za-z0-9+/=\r\n]+$/.test(photo)) {
      profilePhoto.src = photo;
      profilePhoto.hidden = false;
    } else {
      profilePhoto.removeAttribute("src");
      profilePhoto.hidden = true;
    }
    syncSave();
    syncPhoto();
  }

  function syncPhoto(): void {
    upload.disabled = !loadedPerson || loadedPerson !== context.person() || !picture.files?.length;
  }

  picture.addEventListener("change", syncPhoto);
  form.addEventListener("input", syncSave);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (save.disabled || loadedPerson !== context.person()) return;
    void context.guard(async () => {
      const values = Object.fromEntries([...details].filter(([key, input]) => input.value !== original[key])
        .map(([key, input]) => [key, input.value]));
      if (!Object.keys(values).length) return;
      await context.client.execute("profile.save", { person: loadedPerson, values });
      await context.profilesChanged();
      await load(true);
      status.textContent = context.t("Saved for this workspace.");
    });
  });

  return {
    panel, fields, load,
    reset() {
      loadedPerson = "";
      original = {};
      for (const control of details.values()) control.value = "";
      profilePhoto.removeAttribute("src");
      profilePhoto.hidden = true;
      picture.value = "";
      save.disabled = true;
      upload.disabled = true;
      status.textContent = "";
    },
  };
}
