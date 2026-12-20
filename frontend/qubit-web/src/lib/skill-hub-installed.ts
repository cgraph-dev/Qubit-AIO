import type { SkillHubInstalledEntry, SkillHubResult } from "@/lib/api";

/**
 * Candidate backend lock ids for a hub hit. The backend keys a ClawHub install
 * by its lock id (`@owner/slug`, `clawhub/<slug>`) while a hit may carry its
 * bare slug; optional/built-in rows fall back to a source-qualified name. This
 * mirrors `qubit_runtime/apps/shared/src/catalog-install.ts` without requiring
 * the desktop shared package at runtime.
 */
export function skillHubInstallIdentifiers(
  hit: Pick<SkillHubResult, "identifier" | "name" | "source">,
): string[] {
  const out: string[] = [];
  const add = (value: string | null | undefined) => {
    if (value && !out.includes(value)) out.push(value);
  };
  const source = String(hit.source || "").trim().toLowerCase();
  const identifier = String(hit.identifier || "").trim();
  const name = String(hit.name || "").trim();
  const fallback =
    source === "built-in"
      ? null
      : source === "optional"
        ? `official/${name}`
        : name;
  add(identifier || fallback);
  if (source === "clawhub" && identifier && !identifier.startsWith("clawhub/")) {
    add(`clawhub/${identifier}`);
  }
  if (source === "clawhub" && name) add(`clawhub/${name}`);
  add(fallback);
  return out;
}

/** The installed lock entry a hub search/featured hit names, if installed. */
export function installedHubEntry(
  installed: Record<string, SkillHubInstalledEntry>,
  hit: Pick<SkillHubResult, "identifier" | "name" | "source">,
): SkillHubInstalledEntry | undefined {
  for (const identifier of skillHubInstallIdentifiers(hit)) {
    const entry = installed[identifier];
    if (entry) return entry;
  }
  return undefined;
}
