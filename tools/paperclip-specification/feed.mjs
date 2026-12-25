// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { checkTrace, repository } from "./candidates.mjs";

export function draftId(draft) {
  return createHash("sha256").update(JSON.stringify(draft)).digest("hex");
}

// The host supplies the approved project and company. Neither value can
// come from the browser, a chat message or a proposed change.
export function withUpdates(snapshot, feed) {
  const { binding, document } = snapshot;
  assert.equal(feed.version, 1);
  assert.deepEqual(feed.binding, binding);
  assert.equal(feed.draft, draftId(document.draft), "Different component specification");
  const records = new Map((document.candidates ?? []).map((candidate) => [candidate.id, candidate]));
  const seen = new Set();
  for (const candidate of feed.candidates) {
    const { card, result, id } = candidate;
    assert(!seen.has(id), "Duplicate update");
    seen.add(id);
    assert.match(card.issue, /^SDV-[1-9]\d*$/);
    assert.equal(candidate.repository, repository);
    const anchor = document.draft.requirements.find((entry) => entry.id === card.trace.requirements);
    assert(anchor);
    checkTrace(card.trace, result?.related ?? {
      component: anchor.component, requirements: [anchor.id], useCases: anchor.useCases,
      design: anchor.design, testCases: [anchor.testCase],
    }, document.draft);
    if (result) {
      assert.equal(id, [card.issue, result.head, result.qa.run].join("@"));
      assert.equal(card.issue, result.issue);
      assert.equal(result.head, card.revision);
      assert.equal(candidate.pull, repository + "/pull/" + result.pr);
      assert.equal(candidate.changed, Boolean(candidate.observedHead && candidate.observedHead !== result.head));
      const previous = records.get(id);
      if (previous) assert.deepEqual(previous.result, result, "The same run has conflicting evidence");
    } else {
      assert.equal(id, card.issue + "@proposal");
      assert.equal(candidate.task, card.issue);
    }
    records.set(id, candidate);
  }
  return { ...document, candidates: [...records.values()] };
}

export async function currentDocument(snapshot, file) {
  let contents;
  try {
    contents = await readFile(file, "utf8");
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
    return snapshot.document;
  }
  return withUpdates(snapshot, JSON.parse(contents));
}
