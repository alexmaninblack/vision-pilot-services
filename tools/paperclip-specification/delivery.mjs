// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

// Read the coordinator's durable handoff. No chat actions, delivery commands
// or owner decisions are available to this adapter.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, lstatSync, readFileSync, readdirSync } from "node:fs";
import { basename, join } from "node:path";
import { fileURLToPath } from "node:url";
import { bindCandidate, checkTrace, repository } from "./candidates.mjs";

const collector = fileURLToPath(new URL("./collect-candidate.mjs", import.meta.url));
const catalog = "356b5bf8dcfed3461972c222e9a64615e7079a0a";
// Both names refer to Git tree 3e0b3eabb0c7066570e1dd9dd0b872edbf3e3fb0.
const intakeSpecs = new Set([catalog, "edcc06124050cffb958028c3bc73b49324e85366"]);
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const read = (file) => JSON.parse(readFileSync(file, "utf8"));
const optional = (file) => existsSync(file) ? read(file) : undefined;
const digest = (data) => createHash("sha256").update(data).digest("hex");

function prose(text) {
  assert(typeof text === "string" && text.trim() && text.length <= 3000, "Missing or oversized brief");
  assert(!/[\u0400-\u04ff]|\/(?:Volumes|Users)\/|https?:\/\/|-----BEGIN |[\u0000-\u001f]/i.test(text),
    "Use English project prose without local paths or links");
  return text.replace(/\s+/g, " ").trim();
}

// Pending records are proposals only. Neither an analysis nor an unsigned
// test run can supply a result, a product link or a baseline verdict.
export function proposal(draft, { issue, request, base, decision, state, progress }) {
  const { related, brief } = request;
  assert.match(base, /^[a-f0-9]{40}$/);
  assert.deepEqual(brief.requirements, related.requirements);
  const trace = {};
  for (const [tab, group] of Object.entries({
    specification: "useCases", requirements: "requirements", design: "design", "test-cases": "testCases",
  })) {
    assert.equal(related[group].length, 1, "Multiple baseline targets need an explicit mapping");
    trace[tab] = related[group][0];
  }
  checkTrace(trace, related, draft);
  const requirement = draft.requirements.find((entry) => entry.id === trace.requirements);
  const outcome = prose(brief.outcome);
  const acceptance = prose(brief.acceptance);
  const goal = outcome.match(/\bAs an? [^.]+[.]/i)?.[0] ?? outcome.split(/(?<=[.!?])\s/)[0];
  const card = {
    issue, catalog, trace, title: prose(brief.title), useCase: decision?.story || goal,
    requirement: {
      inputs: "An offline input for " + related.component + " within " + requirement.id + " · " + requirement.title + ".",
      rules: [outcome],
      result: acceptance,
    },
    design: decision ? [decision.design] : [
      "The proposal affects " + draft.design.find((item) => item.id === trace.design).title + ".",
      "Technical design is pending. The existing component design remains in effect.",
    ],
    setup: "Prepare synthetic inputs against the recorded base. Keep copies for comparison.",
    steps: [
      ["Exercise the requested behavior and its boundary cases.", acceptance],
      ["Compare the original service behavior and message format with the base.", "Existing interfaces remain unchanged."],
    ],
    scope: "Offline diagnostic only. This evidence does not qualify the full " + trace["test-cases"] +
      " procedure, installation or hardware behavior.",
  };
  return { id: issue + "@proposal", card, state, progress, base, repository };
}

function reviewedDesign(history, request, revision) {
  if (!revision) return;
  const reviews = [];
  for (const folder of readdirSync(history).filter((name) => /^assessment-[a-f0-9]+$/.test(name))) {
    const decision = optional(join(history, folder, "agent-decision.json"));
    if (decision?.answers?.assessment !== "verified") continue;
    const brief = read(join(history, folder, "brief.json"));
    if (brief.revision !== revision) continue;
    assert.equal(brief.requestReference, request.message);
    assert.equal(brief.originRun, request.run);
    assert.deepEqual(brief.trace, request.related);
    const sentence = brief.design["user-stories"]?.match(/\bAs an? [^\n]+/i)?.[0];
    reviews.push({
      story: sentence && prose(sentence.replaceAll("*", "")),
      design: prose(decision.answers.scopeFit),
    });
  }
  assert(reviews.length <= 1, "Ambiguous design decision");
  return reviews[0];
}

// The worker uses a temporary hard link to reserve a handoff. A different
// hold, even one containing the same words, must stop the projection.
function reserved(directory, history, hold, parent) {
  const file = join(history, "reservation.json");
  if (!existsSync(file) || hold.parent !== parent.id || hold.message !== parent.message) return false;
  const left = lstatSync(join(directory, "hold.json"), { bigint: true });
  const right = lstatSync(file, { bigint: true });
  return left.isFile() && right.isFile() && left.dev === right.dev && left.ino === right.ino;
}

function pendingStatus(directory, history, parent, get, decision) {
  const hold = get("hold");
  if (hold && !reserved(directory, history, hold, parent)) {
    const progress = hold.outcome === "expired"
      ? "Requirements Analysis reached its time limit. The worker stopped the native process."
      : "Delivery is on hold. Check the coordinator task for the latest verified step.";
    return { state: "Delivery paused", progress, paused: true };
  }
  // The DCO interaction belongs to the parent even after a QA correction.
  const gate = get("unsigned/decision");
  const submitted = get("unsigned/decision-result");
  if (gate || submitted) {
    assert.equal(gate?.action, "sign");
    assert.match(gate.interaction, uuid);
    if (!submitted) return {
      state: "Awaiting sign-off", progress: "The owner can review the exact candidate in Paperclip Inbox.",
    };
    assert.equal(submitted.interaction, gate.interaction);
    assert.equal(submitted.kind, "sign");
    return submitted.answer === "accepted"
      ? { state: "Sign-off authorized", progress: "Waiting for verified commit evidence and the coordinator reply." }
      : { state: "Delivery paused", progress: "The sign-off request was not accepted.", paused: true };
  }
  if (get("delegated")) return {
    state: "Engineering and verification", progress: "The candidate is being prepared for offline review.",
  };
  if (decision) return {
    state: "Technical assessment recorded", progress: "The reviewed design is available. Offline evidence is pending.",
  };
  const native = (name) => optional(join(history, name + ".json"));
  const exit = native("native-exit");
  if (exit && exit.outcome !== "completed") return {
    state: "Delivery paused", progress: "Native analysis stopped without a verified handoff.", paused: true,
  };
  if (native("parked")) return {
    state: "Technical review", progress: "The original native analysis is parked while agents review the proposal.",
  };
  if (!exit && native("native-wait")) return {
    state: "Analysis delayed", progress: "Waiting for the original process within the extended time limit.",
  };
  return {
    state: "Analysis in progress",
    progress: "Publication requires the verified commit, checks, QA, independent review and coordinator return.",
  };
}

export function fromDelivery(directory, draft, projectId, observation, task) {
  const get = (name) => optional(join(directory, name + ".json"));
  const parent = get("native-intake/parent");
  if (!parent) return;
  const issue = parent.identifier;
  assert.match(issue, /^SDV-[1-9]\d*$/);
  assert.match(parent.message, uuid);
  assert.equal(parent.id, basename(directory));
  const history = join(directory, "native-history", parent.message);
  const binding = optional(join(history, "binding.json"));
  const { scope } = binding ?? {};
  if (task) {
    assert.equal(task.id, parent.id);
    assert.equal(task.identifier, issue);
    assert.equal(task.projectId, projectId);
  }
  if (!scope && !task) return;
  if (scope && (scope.project !== projectId || scope.route !== "offline-addition")) return;
  const pins = get("pins");
  const request = get("request");
  assert.equal(pins.profile.id, "vision-pilot");
  assert(intakeSpecs.has(pins.spec), "Unrecognized specification revision");
  assert.equal(request.message, parent.message);
  if (scope) {
    assert.equal(binding.parent, parent.id);
    assert.equal(binding.source, parent.message);
    assert.equal(scope.originRun, request.run);
    assert.equal(scope.base, pins.main);
    assert.equal(scope.component, request.related.component);
    assert.deepEqual(scope.requirements, request.related.requirements);
  }
  const doc = (key) => optional(join(history, "documents", key, "document.json"))?.revision;
  const decision = reviewedDesign(history, request, doc("requirements-analysis"));
  const documents = {};
  for (const [tab, key] of Object.entries({
    specification: "requirements-analysis", requirements: "requirements-analysis",
    design: "delegated-design", "test-cases": "offline-scope",
  })) if (doc(key)) documents[tab] = key;
  const returned = get("returned");
  const status = pendingStatus(directory, history, parent, get, decision);
  const pending = {
    ...proposal(draft, { issue, request, base: pins.main, decision, ...status }),
    ...(status.paused ? { paused: true } : {}),
    task: issue, documents,
  };
  if (!returned || pending.paused) return pending;
  assert(scope && decision && documents.design && documents["test-cases"], "Missing recorded technical decision");
  const bytes = execFileSync(process.execPath, [collector, directory, issue], {
    stdio: ["ignore", "pipe", "pipe"], timeout: 30000,
  });
  const result = JSON.parse(bytes);
  assert.deepEqual(result.names, [...scope.files].sort());
  const url = new URL("../../specification/candidates/" + issue.toLowerCase() + ".json", import.meta.url);
  const curated = optional(url);
  // For a new request only the validated collector can create the evidence
  // in this branch. A checked-in editorial record always requires its pin.
  const card = curated ?? {
    ...pending.card, revision: result.head, receiptSha256: digest(bytes),
    implementation: result.names.find((name) => name.startsWith("apps/") && name.endsWith(".py")),
    testSource: result.names.find((name) => name.startsWith("tests/") && name.endsWith(".py")),
  };
  const record = bindCandidate(card, bytes, draft, observation);
  return { ...record, documents };
}
