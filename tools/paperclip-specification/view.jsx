// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState } from "react";
import { MarkdownBlock, useHostLocation, useHostNavigation } from "@paperclipai/plugin-sdk/ui";
import manifest from "./manifest.js";
import { CandidateCard } from "./candidate.jsx";
import { addCandidates } from "./records.js";
import { historyLinks } from "./history.mjs";

const tabPrefix = `plugin:${manifest.id}:`;
const runKey = (receipt) => `${receipt.verificationId}@${receipt.completedAt}`;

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
    let timer;
    async function refresh() {
      try {
        if (document.hidden) return;
        const response = await fetch(path, { signal: controller.signal, cache: "no-store" });
        if (!response.ok && response.status !== 404) throw new Error("Specification request failed");
        const data = response.status === 404 ? null : await response.json();
        const history = data?.history
          ? await historyLinks(data.history, companyId, projectId, data.draft.source, controller.signal)
          : {};
        if (!controller.signal.aborted) setResult({ data, history });
      } catch {
        if (!controller.signal.aborted) setResult({ error: true });
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 15000);
      }
    }
    refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [companyId, projectId]);

  if (!companyId || !projectId) return null;
  if (!result) return <p role="status">Loading specification…</p>;
  if (result.error) return <p role="alert">The specification could not be loaded.</p>;
  if (!result.data) return <p>No specification is available for this project and account.</p>;

  const params = new URLSearchParams(search);
  const slot = manifest.ui.slots.find(({ id }) => params.get("tab") === `${tabPrefix}${id}`);
  if (!slot) return null;

  const { draft } = result.data;
  const records = componentRecords(result.data, (url) => navigation.linkProps(url));
  const listing = records[slot.id];
  const requested = params.get("record") ?? listing[0].id;
  const replacement = result.data.candidates?.find((row) => row.card.issue + "@proposal" === requested);
  const selectedId = replacement?.id ?? requested;
  const selected = listing.find(({ id }) => id === selectedId);
  const linkProps = (tab, id) => navigation.linkProps(`${pathname}?${new URLSearchParams({
    tab: `${tabPrefix}${tab}`,
    record: id,
  })}`);
  const original = (key) => result.history[key] ? navigation.linkProps(result.history[key]) : null;
  const baselineReview = original("baseline-review");
  const demoStand = original("demo-stand-integration");
  const { receipt } = result.data;

  return (
    <div className="space-y-4 max-w-5xl" aria-label={`${slot.displayName} · Vision Pilot`}>
      <header className="space-y-1">
        <div className="flex flex-wrap items-baseline gap-x-3 text-sm text-muted-foreground">
          <p>{draft.title} · Baseline {draft.baseline}</p>
          {baselineReview && <a {...baselineReview} className="underline">Baseline review history</a>}
        </div>
        {!baselineReview && <details className="text-sm">
          <summary className="cursor-pointer">Baseline review history</summary>
          <p>Baseline {draft.baseline} · {draft.reviewStatus}. The source company's Board decision is
            unavailable here. Importing the specification grants no approval.</p>
          <p>The recorded {receipt.verificationId} run covers Assessment recovery only.{" "}
            <a {...linkProps("test-results", runKey(receipt))} className="underline">
              View the recorded Assessment result
            </a>
          </p>
        </details>}
        <h2 className="text-xl font-semibold">{slot.displayName}</h2>
        <Scope tab={slot.id} draft={draft} demoStand={demoStand} />
        {result.data.candidates?.length > 0 && <p className="text-sm text-muted-foreground">
          Proposed changes appear below the baseline records. Their offline results are tracked separately.
        </p>}
      </header>
      <div className="grid gap-4 md:grid-cols-3">
        <nav className="flex flex-wrap gap-2 md:flex-col" aria-label={`${slot.displayName} records`}>
          {listing.map(({ id, label, title }) => (
            <a key={id} {...linkProps(slot.id, id)} aria-current={selectedId === id ? "page" : undefined}
              className={`block rounded-lg border p-3 hover:bg-muted ${selectedId === id ? "bg-muted" : ""}`}>
              <span className="block text-sm text-muted-foreground">{label}</span>
              <span className="block font-medium">{title}</span>
            </a>
          ))}
        </nav>
        {selected ? (
          <article key={selected.id} className="min-w-0 space-y-3 rounded-lg border p-4 md:col-span-2" aria-labelledby="vision-record-title">
            <h3 id="vision-record-title" className="text-lg font-semibold">{selected.title}</h3>
            {selected.content}
            <nav className="flex flex-wrap gap-3 border-t pt-3 text-sm" aria-label="Related records">
              {selected.related.map(({ tab, id }) => {
                const target = records[tab].find((record) => record.id === id);
                return <a key={`${tab}:${id}`} {...linkProps(tab, id)} className="underline">{target.reference}</a>;
              })}
            </nav>
          </article>
        ) : <p className="md:col-span-2">This record is unavailable. Select a record from the list.</p>}
      </div>
    </div>
  );
}

function Scope({ tab, draft, demoStand }) {
  const { scope } = draft;
  const integration = demoStand
    ? <a {...demoStand} className="underline">Demo stand integration</a>
    : <details className="text-sm">
        <summary className="cursor-pointer">Demo stand integration</summary>
        <p>Vision Pilot consumes front-camera video and vehicle context. Perception and Assessment
          supply results for the demo system. The demo stand owns the annotated video,
          display and recovery on Pi Cluster and M4 Driving Control.</p>
        <p>The source company's integration record is unavailable here.
          Offline checks do not establish hardware behavior.</p>
      </details>;
  switch (tab) {
    case "specification":
      return <><p className="text-sm text-muted-foreground">{scope.useCases}</p>{integration}</>;
    case "requirements":
      return <details className="text-sm"><summary className="cursor-pointer">Availability boundary</summary><p>{scope.requirements}</p></details>;
    case "design":
      return <details className="text-sm"><summary className="cursor-pointer">Component versions and exchange boundary</summary>
        <p>{scope.design}</p><p>{scope.exchange}</p>{integration}
        <SourceLinks links={scope.designLinks} />
      </details>;
    case "test-cases":
      return <p className="text-sm text-muted-foreground">{scope.verification}</p>;
    case "test-results":
      return <p className="text-sm text-muted-foreground">1 of {draft.testCases.length} draft test cases has a recorded component run.</p>;
  }
}

function SourceLinks({ links }) {
  return (
    <ul className="space-y-1 text-sm">
      {links.map(({ label, url }) => <li key={url}><a className="underline" href={url} target="_blank" rel="noreferrer">{label}</a></li>)}
    </ul>
  );
}

function RequirementContract({ inputs, rules, result }) {
  return <>
    <section>
      <h4 className="font-medium">Inputs</h4>
      <p>{inputs}</p>
    </section>
    <section>
      <h4 className="font-medium">Required behavior</h4>
      <ul className="list-disc space-y-1 pl-5">
        {rules.map((rule) => <li key={rule}>{rule}</li>)}
      </ul>
    </section>
    <section>
      <h4 className="font-medium">Observable result</h4>
      <p>{result}</p>
    </section>
  </>;
}

export function componentRecords({ draft, verification, cardText, receipt, testSource, candidates = [] }, hostLink) {
  const { useCases, requirements, design, testCases } = draft;
  const link = (tab, id) => ({ tab, id });
  const toRequirements = (filter) => requirements.filter(filter).map(({ id }) => link("requirements", id));
  const checksFor = (test) => test.id === receipt.verificationId;
  const outcome = receipt.passed ? "Passed" : "Failed";
  const runId = runKey(receipt);
  const records = {
    specification: useCases.map(({ id, title, description, component, consumer }) => ({
      id, title, label: `${id} · ${component}`,
      reference: `Use case · ${id}`,
      content: <><p className="text-sm text-muted-foreground">{component} → {consumer}</p><p>{description}</p></>,
      related: toRequirements((requirement) => requirement.useCases.includes(id)),
    })),
    requirements: requirements.map((requirement) => ({
      id: requirement.id, title: requirement.title, label: `${requirement.id} · ${requirement.component}`,
      reference: `Requirement · ${requirement.id}`,
      content: <RequirementContract {...requirement.contract} />,
      related: [
        ...requirement.useCases.map((id) => link("specification", id)),
        ...requirement.design.map((id) => link("design", id)),
        link("test-cases", requirement.testCase),
      ],
    })),
    design: design.map(({ id, title, component, links }) => ({
      id, title, label: component,
      reference: `Design · ${title}`,
      content: <>
        <MarkdownBlock content={cardText[id]} />
        <details>
          <summary className="cursor-pointer">Implementation references</summary>
          <SourceLinks links={links} />
        </details>
      </>,
      related: [
        ...toRequirements((requirement) => requirement.design.includes(id)),
        ...requirements.filter((requirement) => requirement.design.includes(id)).map(({ testCase }) => link("test-cases", testCase)),
      ],
    })),
    "test-cases": testCases.map((test) => ({
      id: test.id, title: test.title,
      label: `${test.id} · ${checksFor(test) ? "Offline result available" : "Planned"}`,
      reference: `Test case · ${test.id}`,
      content: <>
        <MarkdownBlock content={cardText[test.id]} />
        {checksFor(test) && <details>
          <summary className="cursor-pointer">Run instructions</summary>
          <p>Run from a clean Vision Pilot Services checkout with Python 3.12.</p>
          <pre className="mt-2 overflow-auto text-sm">{`receipt_dir=$(mktemp -d)\npython3.12 -B tools/verify_assessment_recovery.py --receipt "$receipt_dir/VP-TC-07.json"`}</pre>
        </details>}
        <details>
          <summary className="cursor-pointer">{checksFor(test) ? "Automated test source" : "Reference fixtures"}</summary>
          <SourceLinks links={test.links} />
          {checksFor(test) && <>
            <p className="mt-2 text-sm text-muted-foreground">{verification.testSource}</p>
            <pre className="mt-2 overflow-auto text-sm">{testSource}</pre>
          </>}
        </details>
      </>,
      related: [
        ...toRequirements((requirement) => requirement.testCase === test.id),
        ...design.filter(({ id }) => requirements.some((requirement) =>
          requirement.testCase === test.id && requirement.design.includes(id))).map(({ id }) => link("design", id)),
        ...(checksFor(test) ? [link("test-results", runId)] : []),
      ],
    })),
    "test-results": [{
      id: runId,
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
      related: [link("test-cases", receipt.verificationId), ...toRequirements((requirement) => requirement.testCase === receipt.verificationId)],
    }],
  };
  addCandidates(records, candidates, (candidate, tab) =>
    <CandidateCard candidate={candidate} tab={tab} hostLink={hostLink} />);
  return records;
}
