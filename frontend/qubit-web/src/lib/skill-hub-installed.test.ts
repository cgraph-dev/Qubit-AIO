import { describe, expect, it } from "vitest";

import { installedHubEntry, skillHubInstallIdentifiers } from "./skill-hub-installed";

describe("skill-hub-installed", () => {
  it("matches the exact hub identifier", () => {
    const hit = { identifier: "github:owner/repo/skill", name: "skill", source: "github" };
    expect(skillHubInstallIdentifiers(hit)).toContain("github:owner/repo/skill");
    expect(
      installedHubEntry({ "github:owner/repo/skill": { name: "skill", trust_level: "trusted", scan_verdict: "clean" } }, hit),
    ).toBeTruthy();
  });

  it("maps a bare ClawHub slug to the clawhub/<slug> lock id", () => {
    const hit = { identifier: "@owner/slug", name: "Slug", source: "ClawHub" };
    expect(skillHubInstallIdentifiers(hit)).toEqual(
      expect.arrayContaining(["@owner/slug", "clawhub/@owner/slug"]),
    );
    // A bare slug hit resolves the catalog-prefixed lock entry.
    const bare = { identifier: "slug", name: "Slug", source: "clawhub" };
    expect(
      installedHubEntry({ "clawhub/slug": { name: "Slug", trust_level: "community", scan_verdict: "caution" } }, bare),
    ).toEqual({ name: "Slug", trust_level: "community", scan_verdict: "caution" });
  });

  it("uses the official/<name> identifier for optional rows with no identifier", () => {
    expect(
      skillHubInstallIdentifiers({ identifier: "", name: "demo", source: "optional" }),
    ).toContain("official/demo");
    expect(
      installedHubEntry({ "official/demo": { name: null, trust_level: null, scan_verdict: null } }, {
        identifier: "",
        name: "demo",
        source: "optional",
      }),
    ).toBeTruthy();
  });

  it("returns undefined when nothing matches", () => {
    expect(
      installedHubEntry({}, { identifier: "missing", name: "missing", source: "github" }),
    ).toBeUndefined();
  });
});
