// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

// One-way projection. Run on a coordinator event or against a saved archive.
// The trusted task index comes from the same project as the target snapshot.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";
import { readdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { fromDelivery } from "./delivery.mjs";
import { draftId, withUpdates } from "./feed.mjs";
import { refreshPullHeads } from "./pull-heads.mjs";

const [root, indexPath, output, mode] = process.argv.slice(2);
assert(root && indexPath && output && (!mode || mode === "--watch"),
  "Usage: node sync-deliveries.mjs CHANGES INDEX STAGING_DIRECTORY [--watch]");
if (mode === "--watch") {
  // Serialize scans. A half-written input cannot replace the last valid
  // generation. Wait for the next event before trying again.
  let last;
  for (;;) {
    try {
      const state = execFileSync(process.execPath, [process.argv[1], root, indexPath, output],
        { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], timeout: 60000 });
      if (state !== last) process.stdout.write(state);
      last = state;
    } catch (error) {
      const problem = error.stderr?.toString().split("\n").find((line) => /Error[: ]/.test(line)) ??
        "Check the coordinator archive and project index";
      if (problem !== last) console.error("Update rejected.", problem);
      last = problem;
    }
    await sleep(15000);
  }
}
const { binding, tasks = [], discoverFrom, checkPullHeads = false } = JSON.parse(await readFile(indexPath, "utf8"));
assert.equal(typeof checkPullHeads, "boolean");
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
assert.match(binding.companyId, uuid);
assert.match(binding.projectId, uuid);
const draft = JSON.parse(await readFile(new URL("../../specification/component-requirements-draft.json", import.meta.url)));
const candidates = [];
const indexed = new Set();
for (const task of tasks) {
  assert.match(task.id, uuid);
  assert.match(task.identifier, /^SDV-[1-9]\d*$/);
  assert.equal(task.projectId, binding.projectId);
  assert.equal(task.companyId, binding.companyId);
  assert(!indexed.has(task.id), "Duplicate task index entry");
  indexed.add(task.id);
  const record = fromDelivery(join(root, task.id), draft, binding.projectId,
    checkPullHeads ? undefined : task.observation, task);
  if (record) candidates.push(record);
}
// Without a host task event, wait for the coordinator's own project binding.
// Never infer project membership from a folder name or issue prefix.
if (discoverFrom !== undefined) {
  assert(Number.isSafeInteger(discoverFrom) && discoverFrom > 0);
  for (const entry of await readdir(root, { withFileTypes: true })) {
    if (!entry.isDirectory() || !uuid.test(entry.name) || indexed.has(entry.name)) continue;
    const directory = join(root, entry.name);
    const path = join(directory, "native-intake/parent.json");
    const meta = await readFile(path, "utf8").catch((error) => {
      if (error.code !== "ENOENT") throw error;
    });
    if (!meta) continue;
    const number = /^SDV-([1-9]\d*)$/.exec(JSON.parse(meta).identifier)?.[1];
    if (!number || Number(number) < discoverFrom) continue;
    const record = fromDelivery(directory, draft, binding.projectId);
    if (record) candidates.push(record);
  }
}
candidates.sort((left, right) => left.id.localeCompare(right.id, "en", { numeric: true }));
const feed = { version: 1, binding, draft: draftId(draft), candidates };
const snapshot = { binding, document: { draft } };
withUpdates(snapshot, feed);
const file = join(output, "delivery.json");
const previous = await readFile(file, "utf8").catch((error) => {
  if (error.code !== "ENOENT") throw error;
});
const last = previous === undefined ? undefined : JSON.parse(previous);
if (previous !== undefined) {
  withUpdates(snapshot, last);
  for (const prior of last.candidates.filter((entry) => entry.result)) {
    const same = candidates.find(({ id }) => id === prior.id);
    assert.deepEqual(same?.result, prior.result, "Refusing to erase or replace reviewed evidence");
  }
}
// Only contact GitHub for validated deliveries, after preserving every existing run.
if (checkPullHeads) {
  await refreshPullHeads(candidates, last?.candidates ?? []);
  withUpdates(snapshot, feed);
}
const next = JSON.stringify(feed) + "\n";
if (next !== previous) {
  const tmp = file + "." + randomUUID();
  try {
    await writeFile(tmp, next, { flag: "wx", mode: 0o600 });
    await rename(tmp, file);
  } finally {
    await rm(tmp, { force: true });
  }
}
console.log(next === previous ? "Unchanged" : "Updated", candidates.map((row) => row.id).join(" "));
