import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { TEMPLATES } from "@/lib/spec/templates";

const DOCS = join(__dirname, "../../../../docs/examples");
const COPIES = join(__dirname, "templates");

describe("templates", () => {
  it("are byte-for-byte copies of docs/examples (run npm run sync:templates)", () => {
    const files = readdirSync(DOCS)
      .filter((f) => f.endsWith(".json"))
      .sort();
    expect(readdirSync(COPIES).sort()).toEqual(files);
    for (const f of files) {
      expect(readFileSync(join(COPIES, f), "utf8"), f).toBe(readFileSync(join(DOCS, f), "utf8"));
    }
    expect(TEMPLATES.map((t) => `${t.id}.json`).sort()).toEqual(files);
  });
});
