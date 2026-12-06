import { expect, test } from "bun:test";
import { familyMessages } from "../src/family-locales";

test("the family calculator and route labels resolve in every offered language", async () => {
  const locales = new URL("../../../DNA_Software/Launcher/Locales/", import.meta.url);
  const languages: Array<{ id: string }> = await Bun.file(new URL("languages.json", locales)).json();
  const scripts = await Promise.all(["family-routes", "family-inheritance"].map((name) =>
    Bun.file(new URL(`../src/${name}.ts`, import.meta.url)).text()));
  const labels = new Set(scripts.flatMap((script) => [...script.matchAll(
    /(?:label: |(?:actionButton|labeledInput)\()"([^"\n]+)"/g,
  )].map((match) => match[1])));
  for (const label of [
    "Cousin", "Uncle", "Aunt", "Brother", "Sister", "Half-brother", "Half-sister",
    "Stepbrother", "Stepsister", "Paternal side", "Mother's side", "Line unknown",
    "Parent’s brother (uncle)", "Parent’s sister (aunt)",
    "Documented family paths, not genetically confirmed relationships.",
    "No source identified and tested as measured.",
    "No QC-supported diploid call at this position. Missing means unknown.",
    "Contradictory genotypes; no calculation.", "QC-covered; not clinically confirmed",
    "Probabilities for the genotype at exactly one position per child; no disease risk and no partner compatibility assessment.",
    "Possible inheritance pathways; identical alleles in both parents can make the origin ambiguous.",
  ]) labels.add(label);
  for (const { id } of languages) {
    if (id === "en") continue;
    const catalog = await Bun.file(new URL(id + ".json", locales)).json();
    const messages = { ...catalog, ...familyMessages(id) };
    expect([...labels].filter((label) => !messages[label]?.trim())).toEqual([]);
    expect(messages["No possible transmission at this position."]).not.toBe("No possible transmission at this position.");
  }
  expect(familyMessages("de")["Save relationship path"]).toBe("Verwandtschaftsweg speichern");
  expect(familyMessages("tr")["Half-sister"]).not.toBe("Stepsister");
});
