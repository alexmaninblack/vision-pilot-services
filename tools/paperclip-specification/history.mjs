// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

// Only an explicitly identified original installation can offer Board links.
// The issue number in Git is provenance. It is not a portable identifier.
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const revisions = ["use-cases", "requirements", "design", "component-verification", "traceability"];
const references = ["baseline-review", "demo-stand-integration"];

export function sourceIssue(binding, companyId, projectId) {
  if (!binding || ![companyId, projectId, binding.issueId].every((v) =>
    typeof v === "string" && uuid.test(v))) return null;
  return binding.companyId === companyId && binding.projectId === projectId ? binding.issueId : null;
}

export async function historyLinks(binding, companyId, projectId, source, signal, request = fetch) {
  const issueId = sourceIssue(binding, companyId, projectId);
  if (!issueId) return {};
  const timeout = AbortSignal.timeout(4000);
  const scope = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const path = "/api/issues/" + issueId;
  const read = async (endpoint) => {
    const response = await request(endpoint, { signal: scope, cache: "no-store", redirect: "error" });
    if (!response.ok) throw new Error("Source record unavailable");
    return response.json();
  };
  try {
    const issue = await read(path);
    if (issue.id !== issueId || issue.companyId !== companyId ||
        issue.projectId !== projectId || issue.identifier !== source.issue) return {};
    const documents = await read(path + "/documents");
    const revision = (key) => {
      const rows = documents.filter((row) => row.key === key);
      if (rows.length !== 1) return null;
      const [row] = rows;
      return row.companyId === companyId && row.issueId === issueId &&
        typeof row.latestRevisionId === "string" && uuid.test(row.latestRevisionId) ? row.latestRevisionId : null;
    };
    if (!revisions.every((key) => source.revisions?.[key] &&
        revision(key) === source.revisions[key])) return {};
    return Object.fromEntries(references.filter(revision).map((key) =>
      [key, "/issues/" + issueId + "#document-" + key]));
  } catch {
    // Missing access, missing records and stale exports all keep the portable view.
    return {};
  }
}
