// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

// Host only. Never pass a browser URL, repository path or credential to the plugin.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { displayTime, pullStatus, repository } from "./candidates.mjs";

const repo = new URL(repository).pathname.slice(1);
const execute = promisify(execFile);
const minute = 60_000;

async function getPull(number) {
  const { stdout } = await execute("gh", [
    "api", "--hostname", "github.com", "--method", "GET", "repos/" + repo + "/pulls/" + number,
  ], {
    timeout: 6000, killSignal: "SIGKILL", maxBuffer: 2 * 1024 * 1024,
    env: { ...process.env, GH_PROMPT_DISABLED: "1", GH_NO_UPDATE_NOTIFIER: "1" },
  });
  return JSON.parse(stdout);
}

function nextCheck(check) {
  if (!check) return 0;
  const { attemptedAt, observation } = check;
  const interval = observation?.observedAt !== attemptedAt ? 5 : observation.state === "closed" ? 30 : 1;
  return Date.parse(attemptedAt) + interval * minute;
}

async function observe(result, previous, attemptedAt, get) {
  try {
    const data = await get(result.pr);
    assert.equal(data.base.repo.full_name, repo);
    assert.equal(typeof data.head.sha, "string");
    const observation = {
      number: data.number, url: data.html_url, base: data.base.ref, head: data.head.sha,
      draft: data.draft, state: data.state, merged: data.merged, observedAt: attemptedAt,
    };
    pullStatus(result, observation);
    return { attemptedAt, observation };
  } catch {
    // Neither raw GitHub responses nor CLI diagnostics belong in the shared feed.
    return { attemptedAt, observation: previous?.observation };
  }
}

// One check per PR, even when several independent delivery records share it.
// The previous atomic feed doubles as the cache across short-lived host scans.
export async function refreshPullHeads(candidates, previous, get = getPull, now = Date.now()) {
  const checks = new Map();
  for (const { result, headCheck } of previous) {
    if (result && headCheck && Date.parse(headCheck.attemptedAt) <= now) {
      checks.set(result.pr, headCheck);
    }
  }
  const results = new Map();
  for (const { result } of candidates) {
    if (!result) continue;
    assert(Number.isSafeInteger(result.pr) && result.pr > 0);
    results.set(result.pr, result);
  }
  const due = (result) => nextCheck(checks.get(result.pr));
  const work = [...results.values()].filter((row) => due(row) <= now)
    .sort((a, b) => due(a) - due(b)).slice(0, 6);
  const stamp = new Date(now).toISOString();
  // Bound both parallel requests and latency within the projection watchdog.
  for (let i = 0; i < work.length; i += 2) {
    await Promise.all(work.slice(i, i + 2).map(async (result) => {
      checks.set(result.pr, await observe(result, checks.get(result.pr), stamp, get));
    }));
  }
  for (const candidate of candidates) {
    const { result } = candidate;
    if (!result) continue;
    const check = checks.get(result.pr);
    const observation = check?.observation;
    const pending = nextCheck(check) <= now;
    const current = !pending && observation && observation.observedAt === check.attemptedAt;
    Object.assign(candidate, pullStatus(result, current ? observation : undefined, true), { headCheck: check });
    if (!current) {
      candidate.state = pending ? "HEAD check pending" :
        "HEAD check unavailable · attempted " + displayTime(check.attemptedAt);
      if (observation) {
        const comparison = observation.head === result.head ? "matched" : "differed";
        candidate.state += " · last observed HEAD " + comparison + " at " + displayTime(observation.observedAt);
      }
    }
  }
}
