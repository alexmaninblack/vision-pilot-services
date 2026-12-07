// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState } from "react";

const sourceRepo = "https://github.com/alexmaninblack/vision-pilot-services";

export function SpecificationTab({ context }) {
  const { companyId, entityId } = context;
  return <AssessmentRecovery key={JSON.stringify([companyId, entityId])} companyId={companyId} projectId={entityId} />;
}

function AssessmentRecovery({ companyId, projectId }) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!companyId || !projectId) return;
    const controller = new AbortController();
    const query = new URLSearchParams({ companyId });
    const url = `/api/plugins/sdv-lab.vision-specification/api/projects/${encodeURIComponent(projectId)}/assessment-recovery?${query}`;
    fetch(url, { signal: controller.signal })
      .then(async (response) => {
        if (response.status === 404) return { data: null };
        if (!response.ok) throw new Error("Specification request failed");
        return { data: await response.json() };
      })
      .then((response) => { if (!controller.signal.aborted) setResult(response); })
      .catch(() => { if (!controller.signal.aborted) setResult({ error: true }); });
    return () => controller.abort();
  }, [companyId, projectId]);

  if (!companyId || !projectId) return null;
  if (!result) return <p role="status">Loading specification…</p>;
  if (result.error) return <p role="alert">The specification could not be loaded.</p>;
  if (!result.data) return <p>No specification is available for this project and account.</p>;

  const { spec, receipt, testSource } = result.data;
  const { component, baseline, reviewStatus, useCase, requirement, design, verification } = spec;
  const count = `${receipt.testsRun} of ${verification.checks.length}`;

  return (
    <article className="space-y-4 max-w-3xl" aria-label="Assessment recovery specification">
      <header className="space-y-2">
        <p className="text-sm text-muted-foreground">Baseline {baseline} · {component} · {reviewStatus}</p>
        <h2 className="text-xl font-semibold">{useCase.title}</h2>
        <p>{useCase.description}</p>
        <p className="text-sm text-muted-foreground">{useCase.id}</p>
      </header>
      <details className="rounded-lg border p-4" open>
        <summary className="cursor-pointer font-semibold">{requirement.title} · {requirement.id}</summary>
        <p className="mt-3">{requirement.description}</p>
      </details>
      <details className="rounded-lg border p-4">
        <summary className="cursor-pointer font-semibold">Design and source</summary>
        <p className="mt-3">{design.description}</p>
        <ul className="mt-3 space-y-2">
          {design.source.map(({ label, path, line }) => (
            <li key={path}>
              <a className="underline" href={`${sourceRepo}/blob/${design.sourceRevision}/${path}#L${line}`} target="_blank" rel="noreferrer">{label}</a>
            </li>
          ))}
        </ul>
      </details>
      <details className="rounded-lg border p-4" open>
        <summary className="cursor-pointer font-semibold">{verification.title} · {verification.id}</summary>
        <p className="mt-3"><strong>{receipt.passed ? "Passed" : "Failed"}</strong> · {count} checks · {verification.scope}</p>
        <ul className="mt-3 list-disc space-y-1 pl-5">
          {verification.checks.map(({ test, label }) => <li key={test}>{label}</li>)}
        </ul>
        <details className="mt-4">
          <summary className="cursor-pointer">Read test source</summary>
          <p className="mt-2 text-sm text-muted-foreground">{verification.testSource}</p>
          <pre className="mt-2 overflow-auto text-sm">{testSource}</pre>
        </details>
        <details className="mt-4">
          <summary className="cursor-pointer">Run details and log</summary>
          <p className="mt-2 text-sm">{receipt.environment} · Python {receipt.python} · {receipt.completedAt}</p>
          <p className="mt-2 text-sm">Clean checkout <code className="break-all">{receipt.revision}</code></p>
          <pre className="mt-2 overflow-auto text-sm">{receipt.log}</pre>
        </details>
      </details>
    </article>
  );
}
