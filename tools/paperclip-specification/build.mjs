// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { loadCandidates } from "./candidates.mjs";
import { sourceIssue } from "./history.mjs";

const plugin = fileURLToPath(new URL(".", import.meta.url));
const [receiptPath, outputPath, companyId, projectId, ...candidatePaths] = process.argv.slice(2);
if (!receiptPath || !outputPath || !companyId || !projectId) {
  throw new Error("Usage: node build.mjs RECEIPT OUTPUT COMPANY_ID PROJECT_ID [CANDIDATE_RECEIPT ...]");
}

// Recovery may install a newer viewer while keeping the clean, tested source tree.
const root = resolve(process.env.SDV_VISION_SOURCE_CHECKOUT || resolve(plugin, "../.."));
const git = (...args) => execFileSync("git", ["-c", `safe.directory=${root}`, "-C", root, ...args], { encoding: "utf8" }).trim();
const specBytes = await readFile(join(root, "specification/assessment-recovery.json"));
const spec = JSON.parse(specBytes);
const draft = JSON.parse(await readFile(join(root, "specification/component-requirements-draft.json"), "utf8"));
const cardFiles = [
  ...draft.design.map(({ id }) => [id, `specification/${id}-design.md`]),
  ...draft.testCases.map(({ id }) => [id, `specification/${id.toLowerCase()}.md`]),
];
const receipt = JSON.parse(await readFile(receiptPath, "utf8"));
const testBytes = await readFile(join(root, spec.verification.testSource));
const digest = (bytes) => createHash("sha256").update(bytes).digest("hex");
if (git("status", "--porcelain", "--untracked-files=all") ||
    !/^[0-9a-f]{40}$/.test(receipt.revision) ||
    receipt.verificationId !== spec.verification.id ||
    receipt.specificationSha256 !== digest(specBytes) ||
    receipt.testsSha256 !== digest(testBytes) ||
    receipt.testsRun !== spec.verification.checks.length ||
    !receipt.startedFromCleanCheckout || !receipt.passed) {
  throw new Error("The passing receipt must match the clean checkout and its complete check list.");
}
// A presentation-only update can keep displaying the original test run.
git("merge-base", "--is-ancestor", receipt.revision, "HEAD");
if (git("diff", "--name-only", receipt.revision, "HEAD", "--", ".",
    ":(exclude)README.md", ":(exclude)tools/paperclip-specification/",
    ":(exclude)specification/component-requirements-draft.json",
    ":(exclude)specification/candidates/*.json",
    ...cardFiles.map(([, path]) => `:(exclude)${path}`))) {
  throw new Error("Source or verification inputs changed after this receipt. Re-run VP-TC-07.");
}
const collections = [draft.useCases, draft.requirements, draft.design, draft.testCases];
const [useCases, requirements, designs, testCases] = collections.map((records) => {
  const index = new Map(records.map((record) => [record.id, record]));
  if (!records.length || index.size !== records.length) throw new Error("Empty or duplicate specification records.");
  return index;
});
const covered = { useCases: new Set(), design: new Set(), tests: new Set() };
const hasText = (value) => typeof value === "string" && value.trim().length > 0;
for (const requirement of requirements.values()) {
  const { inputs, rules, result } = requirement.contract ?? {};
  if ("links" in requirement || !hasText(inputs) || !hasText(result) ||
      !Array.isArray(rules) || !rules.length || !rules.every(hasText)) {
    throw new Error(`Incomplete requirement contract for ${requirement.id}.`);
  }
  if (!requirement.useCases.length || !requirement.design.length || !testCases.has(requirement.testCase) ||
      !requirement.useCases.every((id) => useCases.has(id)) || !requirement.design.every((id) => designs.has(id))) {
    throw new Error(`Incomplete trace for ${requirement.id}.`);
  }
  for (const id of requirement.useCases) covered.useCases.add(id);
  for (const id of requirement.design) covered.design.add(id);
  covered.tests.add(requirement.testCase);
}
const testedRequirement = requirements.get(spec.requirement.id);
if (covered.useCases.size !== useCases.size || covered.design.size !== designs.size || covered.tests.size !== testCases.size ||
    testedRequirement?.testCase !== spec.verification.id || !testedRequirement.useCases.includes(spec.useCase.id) ||
    !testedRequirement.design.includes("assessment-recovery") || testedRequirement.title !== spec.requirement.title ||
    testCases.get(spec.verification.id)?.title !== spec.verification.title) {
  throw new Error("The draft contains unlinked records or the retained test receipt does not match its trace.");
}
const testSource = testBytes.toString("utf8").split("class AssessmentRecoveryTests", 2)[1]?.split("\n\nif __name__", 1)[0];
if (!testSource) throw new Error("Assessment recovery test source is missing.");
const cardText = Object.fromEntries(await Promise.all(cardFiles.map(async ([id, path]) => {
  const markdown = await readFile(join(root, path), "utf8");
  if (!markdown.trim()) throw new Error(`Missing readable content for ${id}.`);
  return [id, markdown];
})));

const candidates = await loadCandidates(candidatePaths, draft);
const original = process.env.SDV_VISION_HISTORY;
const issueId = original && sourceIssue(JSON.parse(original), companyId, projectId);
if (original && !issueId) throw new Error("History belongs to a different project or company.");

// Build with the SDK and bundler inside the pinned Paperclip image.
const { build } = await import("/app/node_modules/esbuild/lib/main.js");
const dist = resolve(outputPath, "dist");
await mkdir(join(dist, "ui"), { recursive: true });
await copyFile(join(plugin, "package.json"), join(outputPath, "package.json"));
await copyFile(join(plugin, "manifest.js"), join(dist, "manifest.js"));
await writeFile(join(dist, "snapshot.json"), JSON.stringify({
  binding: { companyId, projectId },
  document: { draft, verification: spec.verification, cardText, candidates,
    ...(issueId ? { history: { companyId, projectId, issueId } } : {}),
    receipt, testSource: `class AssessmentRecoveryTests${testSource.trimEnd()}` },
}, null, 2));

await build({
  entryPoints: [join(plugin, "worker.js")],
  outfile: join(dist, "worker.js"),
  alias: { "@paperclipai/plugin-sdk": "/app/packages/plugins/sdk/dist/index.js" },
  bundle: true,
  format: "esm",
  platform: "node",
  target: "node24",
});
await build({
  entryPoints: [join(plugin, "view.jsx")],
  outfile: join(dist, "ui/index.js"),
  bundle: true,
  format: "esm",
  target: "es2022",
  jsx: "automatic",
  external: ["react", "react/jsx-runtime", "@paperclipai/plugin-sdk/ui"],
});
