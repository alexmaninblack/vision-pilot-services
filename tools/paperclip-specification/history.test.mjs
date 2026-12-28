// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { historyLinks } from "./history.mjs";

const draft = new URL("../../specification/component-requirements-draft.json", import.meta.url);
const { source } = JSON.parse(readFileSync(draft));
const companyId = randomUUID(), projectId = randomUUID(), issueId = randomUUID();
const binding = { companyId, projectId, issueId };
const issue = { companyId, projectId, id: issueId, identifier: source.issue };
const url = "/api/issues/" + issueId;
const expected = {
  "baseline-review": "/issues/" + issueId + "#document-baseline-review",
  "demo-stand-integration": "/issues/" + issueId + "#document-demo-stand-integration",
};
const documents = Object.entries({
  ...source.revisions, "baseline-review": randomUUID(), "demo-stand-integration": randomUUID(),
}).map(([key, latestRevisionId]) => ({ companyId, issueId, key, latestRevisionId }));

test("recovery never resolves a local issue with the same number", async () => {
  let requests = 0;
  for (const proof of [null, {}, { ...binding, issueId: source.issue },
    { ...binding, companyId: randomUUID() }, { ...binding, projectId: randomUUID() }]) {
    assert.deepEqual(await historyLinks(proof, companyId, projectId, source, null,
      () => { requests++; }), {});
  }
  assert.equal(requests, 0);
});

function resolve(record = issue, rows = documents) {
  return historyLinks(binding, companyId, projectId, source, null, async (path) => {
    if (path === url) return Response.json(record);
    if (path === url + "/documents") return Response.json(rows);
    throw new Error("Unrecognized path");
  });
}

test("both direct links require a verified source task and its exact export", async () => {
  assert.deepEqual(await resolve(), expected);
  for (const field of ["companyId", "projectId", "id", "identifier"]) {
    assert.deepEqual(await resolve({ ...issue, [field]: randomUUID() }), {});
  }
  for (const field of ["companyId", "issueId", "latestRevisionId"]) {
    assert.deepEqual(await resolve(issue, [{ ...documents[0], [field]: randomUUID() },
      ...documents.slice(1)]), {});
  }
  assert.deepEqual(await resolve(issue, documents.slice(1)), {});
  assert.deepEqual(await resolve(issue, [...documents, documents[0]]), {});
});

test("each target must exist exactly once in the verified task", async () => {
  for (const [key, link] of Object.entries(expected)) {
    const other = documents.find((row) => row.key !== key && row.key in expected);
    const kept = documents.filter((row) => row !== other);
    for (const rows of [kept, [...documents, other], [...kept, { ...other, issueId: randomUUID() }]]) {
      assert.deepEqual(await resolve(issue, rows), { [key]: link });
    }
  }
});

test("an inaccessible history never hides the specification", async () => {
  for (const read of [() => new Response(null, { status: 403 }), () => { throw new Error(); }]) {
    assert.deepEqual(await historyLinks(binding, companyId, projectId, source, null, read), {});
  }
});
