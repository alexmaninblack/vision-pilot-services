// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

export const repository = "https://github.com/alexmaninblack/vision-pilot-services";

export function checkTrace(trace, related, draft) {
  const requirement = draft.requirements.find((entry) => entry.id === trace.requirements);
  assert(requirement && requirement.component === related.component &&
    requirement.useCases.includes(trace.specification) && requirement.design.includes(trace.design) &&
    requirement.testCase === trace["test-cases"], "Missing baseline trace");
  for (const [tab, group] of Object.entries({
    specification: "useCases", requirements: "requirements", design: "design", "test-cases": "testCases",
  })) {
    assert(related[group].includes(trace[tab]), "Receipt points to a different baseline");
    assert(draft[group].some(({ id }) => id === trace[tab]));
  }
}

// A PR observation is separate from the immutable, reviewed run. Even a
// merged PR does not establish which version is installed on a vehicle.
export function bindCandidate(card, bytes, draft, observation) {
  const { issue, revision, receiptSha256, trace, catalog } = card;
  assert.equal(createHash("sha256").update(bytes).digest("hex"), receiptSha256, "Receipt digest mismatch");
  const result = JSON.parse(bytes);
  assert.equal(result.issue, issue);
  assert.equal(result.head, revision);
  assert.match(revision, /^[a-f0-9]{40}$/);
  assert.match(catalog, /^[a-f0-9]{40}$/);
  assert(Number.isSafeInteger(result.pr) && result.pr > 0);
  assert(result.qa.run && result.review.run && result.qa.run !== result.review.run, "Missing independent run");
  assert(result.candidate.tests > 0 && result.candidate.tests === result.rerun.tests, "QA count mismatch");
  assert(result.names.includes(card.implementation) && result.names.includes(card.testSource));
  checkTrace(trace, result.related, draft);
  assert(card.steps.length && card.steps.every((pair) => pair.length === 2 && pair.every(Boolean)));
  assert(card.requirement.rules.length && card.design.length && card.scope && card.useCase && card.setup);
  return {
    id: [issue, revision, result.qa.run].join("@"), card, result,
    ...pullStatus(result, observation),
  };
}

export function displayTime(timestamp) {
  return new Date(timestamp).toISOString().slice(0, 19).replace("T", " ") + " UTC";
}

// Keep archived snapshots and live checks on the same identity and comparison rules.
export function pullStatus(result, observation, live = false) {
  const pull = repository + "/pull/" + result.pr;
  let state = "Draft at verification · current head unknown";
  let changed = false;
  if (observation) {
    const { number, url, head, base, merged, draft, state: status, observedAt } = observation;
    assert(number === result.pr && url === pull && base === "main", "PR identity mismatch");
    assert.match(head, /^[a-f0-9]{40}$/);
    assert(["open", "closed"].includes(status) && typeof draft === "boolean" &&
      typeof merged === "boolean" && (!merged || status === "closed") && Number.isFinite(Date.parse(observedAt)));
    changed = head !== result.head;
    const label = merged ? "Merged" : status === "closed" ? "Closed without merge" : draft ? "Draft" : "Open";
    const comparison = changed ? "HEAD differs from verified commit" : "HEAD matches verified commit";
    state = live ? label + " · " + comparison + " · checked " + displayTime(observedAt) :
      label + " at " + observedAt;
  }
  return {
    pull, state, changed, repository, observedHead: observation?.head,
  };
}

export async function loadCandidates(paths, draft) {
  const records = [];
  for (const path of paths) {
    const bytes = await readFile(path);
    const { issue } = JSON.parse(bytes);
    assert.match(issue, /^SDV-[1-9]\d*$/);
    const url = new URL("../../specification/candidates/" + issue.toLowerCase() + ".json", import.meta.url);
    const card = JSON.parse(await readFile(url, "utf8"));
    let observation;
    try {
      observation = JSON.parse(await readFile(path + ".pr.json", "utf8"));
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
    }
    const candidate = bindCandidate(card, bytes, draft, observation);
    assert(!records.some(({ id }) => id === candidate.id), "Duplicate candidate");
    records.push(candidate);
  }
  return records;
}
