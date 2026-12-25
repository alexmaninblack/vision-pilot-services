// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { linkSync, mkdirSync, mkdtempSync, rmSync, unlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { bindCandidate, loadCandidates, repository } from "./candidates.mjs";
import { addCandidates } from "./records.js";
import { fromDelivery, proposal } from "./delivery.mjs";
import { draftId, withUpdates } from "./feed.mjs";
import { refreshPullHeads } from "./pull-heads.mjs";

const read = async (path) => JSON.parse(await readFile(new URL("../../specification/" + path, import.meta.url)));
const draft = await read("component-requirements-draft.json");
const source = await read("candidates/sdv-205.json");

const binding = { companyId: "company", projectId: "project" };
const snapshot = { binding, document: { draft } };
const feed = (candidates) => ({ binding, version: 1, draft: draftId(draft), candidates });

function request() {
  return {
    issue: "SDV-987654", base: "1".repeat(40),
    request: {
      related: { component: "Assessment", useCases: ["VP-UC-02"], requirements: ["VP-RQ-03"],
        design: ["assessment-interfaces"], testCases: ["VP-TC-03"] },
      brief: {
        title: "Inspect missing capture context",
        outcome: "As an engineer, I want to identify unavailable context in saved results.",
        acceptance: "Only an unavailable result reporting missing context should match.",
        requirements: ["VP-RQ-03"],
      },
    },
    state: "Analysis in progress", progress: "Awaiting independent evidence.",
  };
}

test("a new Assessment request updates all tabs without a hand-authored card or a pass", () => {
  const input = request();
  const pending = { ...proposal(draft, input), task: input.issue };
  const updated = withUpdates(snapshot, feed([pending]));
  const records = Object.fromEntries(Object.entries(pending.card.trace).map(([tab, id]) => [tab, [{ id, related: [] }]]));
  records["test-results"] = [];
  addCandidates(records, updated.candidates, (record) => record);
  for (const list of Object.values(records)) {
    assert.equal(list.at(-1).id, pending.id);
    assert.equal(list.at(-1).content.result, undefined);
  }
  assert.match(records["test-results"][0].label, /Awaiting evidence/);
  assert.equal(snapshot.document.candidates, undefined);
  assert.throws(() => withUpdates(snapshot, feed([pending, pending])), /Duplicate/);
});

test("one proposal reflects delay, hold, recovery, reservation and corrected DCO across all tabs", (t) => {
  const root = mkdtempSync(join(tmpdir(), "vision-status-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const id = "11111111-2222-3333-4444-555555555555";
  const message = "66666666-7777-8888-9999-000000000000";
  const { issue, base, request: source } = request();
  const task = { id, identifier: issue, projectId: binding.projectId };
  const dir = join(root, id);
  const history = "native-history/" + message;
  for (const name of ["native-intake", history, "unsigned", "revision"]) {
    mkdirSync(join(dir, name), { recursive: true });
  }
  const put = (name, data) => writeFileSync(join(dir, name + ".json"), JSON.stringify(data));
  put("native-intake/parent", { id, identifier: issue, message });
  put("request", { ...source, message });
  put("pins", { main: base, profile: { id: "vision-pilot" }, spec: "356b5bf8dcfed3461972c222e9a64615e7079a0a" });
  const read = () => fromDelivery(dir, draft, binding.projectId, undefined, task);
  const check = (status) => {
    const item = read();
    assert.equal(item.state, status);
    assert.equal(item.id, issue + "@proposal");
    const records = Object.fromEntries(Object.entries(item.card.trace).map(([tab, id]) => [tab, [{ id, related: [] }]]));
    records["test-results"] = [];
    addCandidates(records, [item], (record) => record);
    assert.equal(Object.keys(records).length, 5);
    for (const list of Object.values(records)) {
      const { content, label } = list.at(-1);
      assert.equal(content.state, status);
      assert.equal(content.result, undefined);
      assert.equal(label.includes("Paused"), status === "Delivery paused");
    }
    return item;
  };
  check("Analysis in progress");
  put(history + "/native-wait", { pid: 123 });
  check("Analysis delayed");
  put("hold", { reason: "private details", outcome: "expired" });
  assert(!JSON.stringify(check("Delivery paused")).includes("private details"));
  unlinkSync(join(dir, "hold.json"));
  put(history + "/native-exit", { outcome: "completed" });
  put(history + "/parked", { stage: "requirements-analysis" });
  check("Technical review");
  const reservation = { parent: id, message };
  put(history + "/reservation", reservation);
  put("hold", reservation);
  check("Delivery paused");
  unlinkSync(join(dir, "hold.json"));
  linkSync(join(dir, history, "reservation.json"), join(dir, "hold.json"));
  put("delegated", { parent: id });
  check("Engineering and verification");
  unlinkSync(join(dir, "hold.json"));
  put("unsigned/decision", { action: "sign", interaction: id });
  check("Awaiting sign-off");
  put("unsigned/decision-result", { interaction: message, answer: "accepted", kind: "sign" });
  assert.throws(read);
  put("unsigned/decision-result", { interaction: id, answer: "accepted", kind: "sign" });
  check("Sign-off authorized");
  put("hold", { reason: "private" });
  check("Delivery paused");
});

test("reject mismatched company, project, catalog, task or ambiguous trace", () => {
  const input = request();
  const proposed = proposal(draft, input);
  for (const key of ["companyId", "projectId"]) {
    assert.throws(() => withUpdates(snapshot, { ...feed([]), binding: { ...binding, [key]: "other" } }));
  }
  assert.throws(() => withUpdates(snapshot, { ...feed([]), draft: "other" }));
  assert.throws(() => withUpdates(snapshot, feed([{ ...proposed, task: "SDV-1" }])));
  input.request.related.design.push("assessment-recovery");
  assert.throws(() => proposal(draft, input), /Multiple baseline/);
});

test("never expose the original chat, a private path or a raw URL on a card", () => {
  const input = request();
  input.request.text = "private conversation";
  assert(!JSON.stringify(proposal(draft, input)).includes(input.request.text));
  for (const path of ["/Users/private/work", "/Volumes/private", "https://example.org"]) {
    input.request.brief.outcome = path;
    assert.throws(() => proposal(draft, input), /English project prose/);
  }
});

// Synthetic receipts exercise binding without needing a delivery archive.
function fixture(overrides = {}) {
  const { issue, revision, implementation, testSource, trace } = source;
  const bytes = JSON.stringify({
    issue, head: revision, pr: 18, qa: { run: "one" }, review: { run: "two" },
    candidate: { tests: 2 }, rerun: { tests: 2 }, names: [implementation, testSource],
    related: {
      component: "Perception", useCases: [trace.specification], requirements: [trace.requirements],
      design: [trace.design], testCases: [trace["test-cases"]],
    },
    ...overrides,
  });
  const card = { ...source, receiptSha256: createHash("sha256").update(bytes).digest("hex") };
  const pr = {
    number: 18, url: repository + "/pull/18", base: "main", head: revision,
    draft: true, merged: false, state: "open", observedAt: "2026-12-23T12:00:00Z",
  };
  return { card, bytes, pr };
}

test("a baseline-only package needs no delivery evidence", async () => {
  assert.deepEqual(await loadCandidates([], draft), []);
});

test("all five tabs link both ways without qualifying the baseline procedure", () => {
  const { card, bytes } = fixture();
  const candidate = bindCandidate(card, bytes, draft);
  const records = Object.fromEntries(Object.entries(card.trace).map(([tab, id]) => [tab, [{ id, related: [] }]]));
  const historical = { id: "VP-TC-07", related: [] };
  records["test-results"] = [historical];
  addCandidates(records, [candidate], (record, tab) => [record.result.head, record.result.qa.run, tab]);
  for (const [tab, [baseline, proposal]] of Object.entries(records)) {
    assert.deepEqual(proposal.content, [card.revision, "one", tab]);
    for (const other of Object.keys(records).filter((other) => other !== tab)) {
      assert(proposal.related.some((ref) => ref.tab === other && ref.id === candidate.id));
    }
    if (tab !== "test-results") {
      assert.deepEqual(baseline.related, [{ tab, id: candidate.id }]);
      assert(proposal.related.some((ref) => ref.tab === tab && ref.id === baseline.id));
    }
  }
  assert.deepEqual(historical, { id: "VP-TC-07", related: [] });
  assert(!records["test-cases"][0].related.some((ref) => ref.tab === "test-results"));
});

test("unknown PR head never implies a live pass", () => {
  const { card, bytes } = fixture();
  const record = bindCandidate(card, bytes, draft);
  assert.match(record.state, /unknown/);
  assert.equal(record.observedHead, undefined);
});

const now = Date.parse("2026-12-25T15:00:00Z");
function pull(number = 18, head = source.revision) {
  return {
    number, html_url: repository + "/pull/" + number, head: { sha: head },
    base: { ref: "main", repo: { full_name: repository.slice("https://github.com/".length) } },
    draft: true, merged: false, state: "open", body: "private thread",
  };
}
function completed(pr = 18, revision = source.revision) {
  const { card, bytes } = fixture({ pr, head: revision });
  return bindCandidate({ ...card, revision }, bytes, draft);
}

test("open PRs refresh once per minute even across new host processes and changed heads", async () => {
  const record = completed();
  const original = structuredClone(record);
  const requests = [];
  const get = (number) => {
    requests.push(number);
    return pull(number, requests.length === 1 ? source.revision : "f".repeat(40));
  };
  await refreshPullHeads([record], [], get, now);
  assert.match(record.state, /Draft · HEAD matches verified commit · checked 2026-12-25 15:00:00 UTC/);
  assert.equal(record.observedHead, record.result.head);
  assert(!JSON.stringify(record).includes("private thread"));
  const saved = JSON.parse(JSON.stringify(record));
  const next = completed();
  await refreshPullHeads([next], [saved], get, now + 59_999);
  assert.deepEqual(next, record);
  await refreshPullHeads([next], [saved], get, now + 60_000);
  assert.deepEqual(requests, [18, 18]);
  assert.equal(next.changed, true);
  assert.match(next.state, /HEAD differs/);
  assert.equal(next.observedHead, "f".repeat(40));
  assert.equal(next.id, original.id);
  assert.deepEqual(next.result, original.result);
  assert.deepEqual(next.card, original.card);
  assert.equal(withUpdates(snapshot, feed([next])).candidates[0].changed, true);
});

test("unavailable GitHub retains the historical run and backs off without a false match", async () => {
  const record = completed();
  await refreshPullHeads([record], [], pull, now);
  const failed = completed();
  let calls = 0;
  const offline = () => { calls++; throw new Error("private diagnostic"); };
  await refreshPullHeads([failed], [record], offline, now + 60_000);
  assert.match(failed.state, /HEAD check unavailable.*last observed HEAD matched/);
  assert(!JSON.stringify(failed).includes("private diagnostic"));
  assert.equal(failed.observedHead, undefined);
  assert.deepEqual(failed.result, record.result);
  const next = completed();
  await refreshPullHeads([next], [failed], offline, now + 359_999);
  assert.equal(calls, 1);
  await refreshPullHeads([next], [failed], pull, now + 360_000);
  assert.match(next.state, /HEAD matches/);
});

test("wrong identity, invalid HEAD or retargeted PR cannot certify the reviewed run", async () => {
  for (const bad of [pull(19), pull(18, "abcdef"), { ...pull(), html_url: "https://example.org" },
    { ...pull(), base: { ...pull().base, ref: "release" } },
    { ...pull(), base: { ...pull().base, repo: { full_name: "other/project" } } },
    { ...pull(), merged: true }]) {
    const records = [completed(), completed(19)];
    await refreshPullHeads(records, [], (n) => n === 18 ? bad : pull(n), now);
    assert.match(records[0].state, /unavailable/);
    assert.equal(records[0].observedHead, undefined);
    assert.match(records[1].state, /HEAD matches/);
  }
});

test("one live HEAD is compared separately to each verified revision and never to proposals", async () => {
  const pending = proposal(draft, request());
  const records = [completed(), completed(18, "f".repeat(40)), pending];
  const calls = [];
  await refreshPullHeads(records, [], (n) => { calls.push(n); return pull(n); }, now);
  assert.deepEqual(calls, [18]);
  assert.equal(records[0].changed, false);
  assert.equal(records[1].changed, true);
  assert.deepEqual(pending, proposal(draft, request()));
});

test("overflow waits for the next scan and closed PRs refresh less often", async () => {
  const rows = Array.from({ length: 7 }, (_, index) => completed(11 + index));
  const calls = [];
  const get = (n) => { calls.push(n); return { ...pull(n), state: "closed", merged: true }; };
  await refreshPullHeads(rows, [], get, now);
  assert.equal(calls.length, 6);
  assert.match(rows[6].state, /pending/);
  const next = structuredClone(rows);
  await refreshPullHeads(next, rows, get, now + 60_000);
  assert.equal(calls.length, 7);
  assert(next.every((row) => row.state.startsWith("Merged")));
  await refreshPullHeads(rows, next, get, now + 30 * 60_000);
  assert.equal(calls.length, 13);
});

test("a changed head retains the old identity and evidence", () => {
  const { card, bytes, pr } = fixture();
  const old = bindCandidate(card, bytes, draft, pr);
  const next = bindCandidate(card, bytes, draft, { ...pr, head: "a".repeat(40) });
  assert.match(old.state, /^Draft/);
  assert.equal(old.changed, false);
  assert.equal(next.changed, true);
  assert.equal(next.id, old.id);
  assert.deepEqual(next.result, old.result);
  assert.notEqual(next.observedHead, next.result.head);
});

test("merged and closed observations remain distinct from installation", () => {
  const { card, bytes, pr } = fixture();
  const closed = { ...pr, draft: false, state: "closed" };
  assert.match(bindCandidate(card, bytes, draft, closed).state, /^Closed without merge/);
  assert.match(bindCandidate(card, bytes, draft, { ...closed, merged: true }).state, /^Merged/);
  assert.throws(() => bindCandidate(card, bytes, draft, { ...pr, merged: true }));
});

test("refuse a different repository, issue, product or unreviewed receipt", () => {
  const { card, bytes, pr } = fixture();
  assert.throws(() => bindCandidate(card, bytes, draft, { ...pr, url: "https://example.org" }));
  assert.throws(() => bindCandidate({ ...card, issue: "SDV-197" }, bytes, draft));
  assert.throws(() => bindCandidate({ ...card, revision: "a".repeat(40) }, bytes, draft));
  assert.throws(() => bindCandidate(card, bytes + " ", draft), /digest/);
  assert.throws(() => bindCandidate(source, bytes, draft), /digest/);
});

test("a mismatched baseline, QA count or reviewer blocks the import", () => {
  const { card, bytes } = fixture();
  const trace = { ...card.trace, "test-cases": "VP-TC-07" };
  assert.throws(() => bindCandidate({ ...card, trace }, bytes, draft), /trace/);
  for (const change of [{ rerun: { tests: 0 } }, { review: { run: "one" } }]) {
    const invalid = fixture(change);
    assert.throws(() => bindCandidate(invalid.card, invalid.bytes, draft));
  }
});
