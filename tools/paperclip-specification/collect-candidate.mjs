// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

// Project delivery evidence stays outside Git. Only export the fields used
// by the read-only specification. Never copy raw request or agent records.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");
const [change, issue] = process.argv.slice(2);
assert(change && /^SDV-[1-9]\d*$/.test(issue), "Usage: node collect-candidate.mjs CHANGE_DIRECTORY SDV-N");
const read = (name) => JSON.parse(readFileSync(join(change, name + ".json"), "utf8"));
const completion = read("completion");
// The first attempt lives at the root. A technical correction has a
// revision directory. Never select by timestamp or prefer an older pass.
const locations = ["signed/", "revision/signed/"].filter((prefix) =>
  existsSync(join(change, prefix + "verified.json")) && read(prefix + "verified").head === completion.head);
assert.equal(locations.length, 1, "Expected exactly one completed delivery for this commit");
const archive = join(change, locations[0], "candidate");
const checkout = existsSync(join(archive, ".git")) ? archive : root;
const git = (...args) => execFileSync("git", ["--no-replace-objects", "-C", checkout, ...args], {
  env: { ...process.env, GIT_OPTIONAL_LOCKS: "0", GIT_NO_LAZY_FETCH: "1" },
});
const signed = (name) => read(locations[0] + name);
const { head, tests, verdicts, links } = signed("verified");
const { base, tree } = signed("patch");
const pr = signed("published");
const source = read("pins");
const { related } = read("request");
const { dispatch, summary } = signed("full-qa/qa-result");
const document = (name) => {
  const { revision, digest } = signed(name + "/document");
  assert.match(digest, /^[a-f0-9]{64}$/);
  return { revision, digest };
};
const checks = document("signed-checks");
assert.match(head, /^[a-f0-9]{40}$/);
assert.match(base, /^[a-f0-9]{40}$/);
assert.equal(git("show", "-s", "--format=%P %T", head).toString().trim(), base + " " + tree);
assert.equal(source.main, base);
assert.equal(pr.headRefOid, head);
assert(pr.isDraft && pr.state === "OPEN" && pr.baseRefName === "main");
assert.equal(pr.url, "https://github.com/alexmaninblack/vision-pilot-services/pull/" + pr.number);
assert.equal(completion.head, head);
assert.deepEqual(completion.links, { ...links, pr: pr.url });
assert.deepEqual(read("returned").links, completion.links);
for (const name of ["report", "log"]) {
  assert.equal(links[name], "/SDV/issues/" + issue + "#document-verification-" + name);
}
assert.equal(tests.regression.passed, true);
const names = git("diff", "--name-only", "-z", base, head).toString().split("\0").filter(Boolean);
assert.deepEqual(names.sort(), Object.keys(tests.regression.files).sort());
for (const name of names) {
  assert.equal(sha256(git("show", head + ":" + name)), tests.regression.files[name]);
}
function passed(result, commit) {
  assert.equal(result.revision, commit);
  assert.equal(sha256(result.log), result.sha256);
  const match = result.log.match(/\nRan (\d+) tests in [0-9.]+s\n\nOK\n?$/);
  assert(match && Number(match[1]) === result.tests && result.tests > 0);
  return { tests: result.tests, digest: result.sha256 };
}
assert.deepEqual(summary, tests.qa);
assert.equal(summary.passed, true);
assert.equal(summary.tests, tests.candidate.tests);
for (const key of ["run", "agent", "task", "role"]) assert.equal(dispatch[key], verdicts.qa[key]);
assert.notEqual(verdicts.qa.agent, verdicts.reviewer.agent);
assert.notEqual(verdicts.qa.run, verdicts.reviewer.run);
function decision(role) {
  const { identifier, comment, run, decision, reason, agent } = verdicts[role];
  assert.equal(verdicts[role].role, role);
  assert.equal(decision, "pass");
  assert(agent && comment && run && reason.includes(head) && reason.includes(checks.revision));
  return { issue: identifier, comment, run };
}
const findings = (tests.resolvedFindings ?? []).map(({ identifier, comment, decision, tree: prior }) => {
  assert.equal(decision, "revise");
  assert.notEqual(prior, tree);
  return { issue: identifier, comment };
});
const receipt = {
  issue, head, base, tree, pr: pr.number, spec: source.spec, related, names,
  before: passed(tests.base, base), candidate: passed(tests.candidate, head),
  rerun: passed(summary, head), qa: decision("qa"), review: decision("reviewer"),
  findings, checks, report: document("verification-report"), log: document("verification-log"),
};
const output = JSON.stringify(receipt, null, 2) + "\n";
console.error(issue + " receipt SHA-256 " + sha256(output));
process.stdout.write(output);
