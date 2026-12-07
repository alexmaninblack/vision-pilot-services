// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState } from "react";
import { useHostLocation, useHostNavigation } from "@paperclipai/plugin-sdk/ui";
import manifest from "./manifest.js";

const sourceRepo = "https://github.com/alexmaninblack/vision-pilot-services";
const tabPrefix = `plugin:${manifest.id}:`;

export function TraceTab({ context }) {
  const { companyId, entityId } = context;
  return <AssessmentTrace key={JSON.stringify([companyId, entityId])} companyId={companyId} projectId={entityId} />;
}

function AssessmentTrace({ companyId, projectId }) {
  const { pathname, search } = useHostLocation();
  const navigation = useHostNavigation();
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!companyId || !projectId) return;
    const controller = new AbortController();
    const query = new URLSearchParams({ companyId });
    const path = `/api/plugins/${manifest.id}/api/projects/${encodeURIComponent(projectId)}/assessment-recovery?${query}`;
    fetch(path, { signal: controller.signal })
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

  const params = new URLSearchParams(search);
  const slot = manifest.ui.slots.find(({ id }) => params.get("tab") === `${tabPrefix}${id}`);
  if (!slot) return null;

  const { spec } = result.data;
  const records = assessmentRecords(result.data);
  const record = records[slot.id];
  const requested = params.get("record");
  const selected = !requested || requested === record.id;
  const linkProps = (id) => navigation.linkProps(`${pathname}?${new URLSearchParams({
    tab: `${tabPrefix}${id}`,
    record: records[id].id,
  })}`);

  return (
    <div className="space-y-4 max-w-5xl" aria-label={`${slot.displayName} · ${spec.component}`}>
      <header className="space-y-1">
        <p className="text-sm text-muted-foreground">Baseline {spec.baseline} · {spec.component} · {spec.reviewStatus}</p>
        <h2 className="text-xl font-semibold">{slot.displayName}</h2>
      </header>
      <div className="grid gap-4 md:grid-cols-3">
        <nav aria-label={`${slot.displayName} records`}>
          <a {...linkProps(slot.id)} aria-current={selected ? "page" : undefined} className="block rounded-lg border p-3 hover:bg-muted">
            <span className="block text-sm text-muted-foreground">{record.label}</span>
            <span className="block font-medium">{record.title}</span>
          </a>
        </nav>
        {selected ? (
          <article className="min-w-0 space-y-3 rounded-lg border p-4 md:col-span-2" aria-labelledby="vision-record-title">
            <h3 id="vision-record-title" className="text-lg font-semibold">{record.title}</h3>
            {record.content}
            <nav className="flex flex-wrap gap-3 border-t pt-3 text-sm" aria-label="Related records">
              {record.related.map((id) => (
                <a key={id} {...linkProps(id)} className="underline">{records[id].reference}</a>
              ))}
            </nav>
          </article>
        ) : <p className="md:col-span-2">This record is unavailable. Select a record from the list.</p>}
      </div>
    </div>
  );
}

function assessmentRecords({ spec, receipt, testSource }) {
  const { useCase, requirement, design, verification } = spec;
  const outcome = receipt.passed ? "Passed" : "Failed";
  return {
    specification: {
      id: useCase.id,
      label: useCase.id,
      title: useCase.title,
      reference: `Use case · ${useCase.id}`,
      content: <p>{useCase.description}</p>,
      related: ["requirements"],
    },
    requirements: {
      id: requirement.id,
      label: requirement.id,
      title: requirement.title,
      reference: `Requirement · ${requirement.id}`,
      content: <p>{requirement.description}</p>,
      related: ["specification", "design", "test-cases"],
    },
    design: {
      id: "assessment-recovery",
      label: "Assessment",
      title: "Temporal gate and recovery",
      reference: "Design · Temporal gate and recovery",
      content: <>
        <p>{design.description}</p>
        <ul className="space-y-2">
          {design.source.map(({ label, path, line }) => (
            <li key={path}>
              <a className="underline" href={`${sourceRepo}/blob/${design.sourceRevision}/${path}#L${line}`} target="_blank" rel="noreferrer">{label}</a>
            </li>
          ))}
        </ul>
      </>,
      related: ["requirements", "test-cases"],
    },
    "test-cases": {
      id: verification.id,
      label: verification.id,
      title: verification.title,
      reference: `Test case · ${verification.id}`,
      content: <>
        <p>{verification.scope}</p>
        <ul className="list-disc space-y-1 pl-5">
          {verification.checks.map(({ test, label }) => <li key={test}>{label}</li>)}
        </ul>
        <details>
          <summary className="cursor-pointer">Read test source</summary>
          <p className="mt-2 text-sm text-muted-foreground">{verification.testSource}</p>
          <pre className="mt-2 overflow-auto text-sm">{testSource}</pre>
        </details>
      </>,
      related: ["requirements", "design", "test-results"],
    },
    "test-results": {
      id: `${verification.id}@${receipt.completedAt}`,
      label: `${outcome} · ${receipt.testsRun} of ${verification.checks.length} checks`,
      title: "Assessment recovery run",
      reference: `Test result · ${outcome}`,
      content: <>
        <p><strong>{outcome}</strong> · {receipt.testsRun} of {verification.checks.length} checks</p>
        <p>{verification.scope}</p>
        <details>
          <summary className="cursor-pointer">Run details and log</summary>
          <p className="mt-2 text-sm">{receipt.environment} · Python {receipt.python} · {receipt.completedAt}</p>
          <p className="mt-2 text-sm">Clean checkout <code className="break-all">{receipt.revision}</code></p>
          <pre className="mt-2 overflow-auto text-sm">{receipt.log}</pre>
        </details>
      </>,
      related: ["test-cases", "requirements"],
    },
  };
}
