import { el } from "./dom";
import { actionButton, labeledInput, profilePanel, statusLine, type PanelContext } from "./profile-panels";

type Job = { job: string; person: string };
type Check = {
  token: string; profile_uuid: string; incoming_name: string; incoming_updated: string;
  local_updated?: string; warning?: string; conflict: boolean;
};

export function profileBackup(context: PanelContext) {
  const { panel, fields } = profilePanel("Back up & transfer profile");
  const destination = el("input", { type: "text" });
  const backup = el("input", { type: "text" });
  const notes = statusLine();
  const outcome = statusLine();
  const review = el("div", { className: "workflow-inputs" });
  let job: Job | undefined;
  let restoring = false;
  let checkedFolder = "";

  function syncPaths(): void {
    exportProfile.disabled = !context.person() || !destination.value.trim();
    check.disabled = !backup.value.trim();
  }

  function clearCheck(): void {
    job = undefined;
    restoring = false;
    checkedFolder = "";
    review.replaceChildren();
    notes.textContent = "";
    outcome.textContent = "";
    read.disabled = true;
  }

  const folderPicker = (input: HTMLInputElement) => {
    const button = actionButton("Choose a local path", () => void context.guard(async () => {
      const folder = await context.pick(true, false);
      if (typeof folder !== "string") return;
      input.value = folder;
      if (input === backup) clearCheck();
      syncPaths();
    }));
    button.hidden = !context.client.usesDesktopBridge;
    return button;
  };
  const exportProfile = actionButton("Create profile export", () => void context.guard(async () => {
    const target = destination.value.trim();
    const person = context.person();
    if (!person || !target) return;
    const result = await context.client.execute<Job>("profile.export", { person, destination: target });
    await context.showJob(result.job);
  }));
  const check = actionButton("1 · Check backup", () => void context.guard(async () => {
    const folder = backup.value.trim();
    if (!folder) throw new Error("Choose backup folder");
    clearCheck();
    job = await context.client.execute<Job>("profile.import.check", { person: context.person(), folder });
    checkedFolder = folder;
    notes.textContent = context.t("Operation started. It remains visible in Jobs.");
    read.disabled = false;
  }));
  const read = actionButton("Refresh status", () => void context.guard(async () => {
    if (!job || backup.value.trim() !== checkedFolder) return;
    const locator = { person: job.person, job: job.job };
    const result = await context.client.execute<{ status: { status: string; error?: string; target_person?: string } }>("job.read", locator);
    if (job?.job !== locator.job || backup.value.trim() !== checkedFolder) return;
    outcome.textContent = context.t(result.status.error || result.status.status);
    if (/^(failed|cancelled|canceled)$/i.test(result.status.status)) {
      read.disabled = true;
      return;
    }
    if (result.status.status !== "Complete") return;
    if (restoring) {
      read.disabled = true;
      await context.profilesChanged(result.status.target_person);
      return;
    }
    const payload = await context.client.execute<{ text: string; truncated: boolean }>("result.read_text", { ...locator, file: "result.json" });
    if (job?.job !== locator.job || backup.value.trim() !== checkedFolder) return;
    if (payload.truncated) throw new Error("Failed");
    const verified = JSON.parse(payload.text) as Check;
    if (!verified || typeof verified.token !== "string" || !verified.token ||
        typeof verified.conflict !== "boolean" || typeof verified.profile_uuid !== "string" ||
        typeof verified.incoming_name !== "string") throw new Error("Failed");
    read.disabled = true;
    const approval = el("input", { type: "checkbox" });
    const restore = actionButton(verified.conflict ? "2 · Restore reviewed version" : "2 · Import as new profile", () =>
      void context.guard(async () => {
        if ((verified.conflict && !approval.checked) || backup.value.trim() !== checkedFolder) return;
        job = await context.client.execute<Job>("profile.import", {
          person: context.person(), folder: checkedFolder, token: verified.token,
          replace: verified.conflict && approval.checked,
        });
        restoring = true;
        review.replaceChildren();
        read.disabled = false;
        notes.textContent = context.t("Operation started. It remains visible in Jobs.");
      }));
    restore.disabled = verified.conflict;
    approval.addEventListener("change", () => { restore.disabled = !approval.checked; });
    review.replaceChildren(
      el("strong", { text: verified.incoming_name }),
      el("p", { label: verified.warning || "Review changes" }),
      el("p", { text: [verified.profile_uuid, verified.incoming_updated, verified.local_updated].filter(Boolean).join(" · ") }),
    );
    if (verified.conflict) review.append(labeledInput(
      "I reviewed the comparison and want to replace this UUID profile. A pre-import backup will be created.", approval,
    ));
    review.append(restore);
    context.localize(review);
  }));
  read.disabled = true;
  destination.addEventListener("input", syncPaths);
  backup.addEventListener("input", () => { clearCheck(); syncPaths(); });
  syncPaths();
  fields.append(
    el("p", { className: "muted", label: "Includes profile details, reports, source DNA, analysis outputs and family links. Tool installations and shared reference panels are separate. Backups contain private, unencrypted data." }),
    labeledInput("Profile export destination", destination), folderPicker(destination), exportProfile,
    el("h3", { label: "Import a complete profile" }),
    labeledInput("Profile backup folder", backup), folderPicker(backup), check, read, notes, outcome, review,
  );
  return {
    panel, fields,
    async load() { syncPaths(); },
    reset() { destination.value = ""; backup.value = ""; clearCheck(); syncPaths(); },
  };
}
