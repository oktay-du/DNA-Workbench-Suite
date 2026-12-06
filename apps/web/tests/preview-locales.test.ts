import { expect, test } from "bun:test";
import { previewMessages } from "../src/preview-locales";

test("every supported locale has the same preview labels", async () => {
  const manifest = new URL("../../../DNA_Software/Launcher/Locales/languages.json", import.meta.url);
  const languages: Array<{ id: string }> = await Bun.file(manifest).json();
  const commonKeys = Object.keys(previewMessages("es"));
  expect(commonKeys.length).toBeGreaterThan(0);
  for (const { id } of languages) {
    const messages = previewMessages(id);
    if (id === "en") expect(messages).toEqual({});
    else expect(Object.keys(messages)).toEqual(expect.arrayContaining(commonKeys));
    if (id !== "en") expect(messages["Saved AI context"]).not.toBe("Saved AI context");
  }
  expect(previewMessages("unknown")).toEqual({});
});

test("German and Turkish specialist controls have local labels", () => {
  expect(previewMessages("de")["Replace"]).toBe("Ersetzen");
  expect(previewMessages("tr")["Create an empty profile"]).toBe("Boş profil oluştur");
});
