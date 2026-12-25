// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

function External({ url, children }) {
  return <a className="underline" href={url} target="_blank" rel="noreferrer">{children}</a>;
}

function Identity({ candidate, hostLink }) {
  const { card, result, repository, pull, state, changed, observedHead } = candidate;
  const commit = (sha) => <External url={repository + "/commit/" + sha}>
    <code title={sha}>{sha.slice(0, 10)}</code>
  </External>;
  if (!result) return <section className="rounded-lg border p-3 text-sm space-y-1">
    <p><strong>{card.issue} · Proposed change</strong> · {state}</p>
    {candidate.paused && <p role="status">{candidate.progress}</p>}
    <p>Source base {commit(candidate.base)} · Specification {commit(card.catalog)}</p>
    <p>Baseline 1.0 is unchanged. No verified product commit is claimed.</p>
    {candidate.task && <a className="underline" {...hostLink("/issues/" + candidate.task)}>Open coordinator task</a>}
  </section>;
  return <section className="rounded-lg border p-3 text-sm space-y-1">
    <p><strong>{card.issue} · Proposed change</strong> · <External url={pull}>PR #{result.pr}</External> · {state}</p>
    {changed && <p role="alert"><strong>Head changed.</strong> No result for {commit(observedHead)}.
      The evidence below applies only to the earlier commit.</p>}
    <p>Product {commit(result.head)} · Specification {commit(card.catalog)} · QA run <code title={result.qa.run}>{result.qa.run.slice(0, 12)}</code></p>
    <p>Installation status unknown. Baseline 1.0 is unchanged.</p>
    <details>
      <summary className="cursor-pointer">Exact revisions and run IDs</summary>
      <div className="break-all">
        <p>Reviewed product · {result.head}</p>
        <p>Base · {result.base}</p>
        <p>Specification at intake · {result.spec}</p>
        <p>Published specification · {card.catalog}</p>
        <p>QA · {result.qa.run}</p>
        <p>Independent review · {result.review.run}</p>
      </div>
    </details>
  </section>;
}

function Result({ candidate, hostLink }) {
  const { card, result } = candidate;
  if (!result) return <>
    <p><strong>{candidate.paused ? "No verified result" : "Awaiting offline evidence"}</strong></p>
    {!candidate.paused && <p>{candidate.progress}</p>}
    <p>{card.scope}</p>
  </>;
  const issue = (id, suffix, label) =>
    <a className="underline" {...hostLink("/issues/" + id + suffix)}>{label}</a>;
  const verdict = (record) => issue(record.issue, "#comment-" + record.comment, record.issue);
  return <>
    <p><strong>Offline checks passed on {result.head.slice(0, 10)}</strong></p>
    <p>The existing suite passed {result.before.tests} tests on the base. The candidate passed {result.candidate.tests} tests.
      QA independently ran the same {result.rerun.tests} tests on that commit.</p>
    <p>{card.scope}</p>
    <p>{issue(card.issue, "#document-verification-report", "Verification report")} · {
      issue(card.issue, "#document-verification-log", "Runner receipt and full log")} · {
      issue(card.issue, "#document-signed-checks", "Checks before QA")}</p>
    <h4 className="font-medium">Review history</h4>
    {result.findings.map((item) => <p key={item.comment}>Earlier change request · {verdict(item)}</p>)}
    {card.fix && <p>{issue(card.fix, "", "Correction")} · {card.finding}</p>}
    <p>QA passed · {verdict(result.qa)}. Independent review passed · {verdict(result.review)}.</p>
    <details>
      <summary className="cursor-pointer">Evidence revisions and checksums</summary>
      <p className="text-sm">Compare these IDs if a document has since been updated.
        Document digests exclude leading and trailing whitespace.</p>
      {["checks", "report", "log"].map((key) => <p key={key} className="break-all text-sm">
        {key} · {result[key].revision} · SHA-256 {result[key].digest}
      </p>)}
    </details>
  </>;
}

function Detail({ tab, candidate, hostLink }) {
  const { card, repository, result } = candidate;
  const source = (path, title) => <details>
    <summary className="cursor-pointer">{title}</summary>
    <External url={repository + "/blob/" + result.head + "/" + path}>{path}</External>
  </details>;
  switch (tab) {
    case "specification":
      return <p>{card.useCase}</p>;
    case "requirements":
      return <>
        <h4 className="font-medium">Proposed diagnostic rule</h4>
        <p>{card.requirement.inputs}</p>
        <ul className="list-disc space-y-1 pl-5">{card.requirement.rules.map((rule) => <li key={rule}>{rule}</li>)}</ul>
        <p>{card.requirement.result}</p>
      </>;
    case "design":
      return <>{card.design.map((paragraph) => <p key={paragraph}>{paragraph}</p>)}
        {result && source(card.implementation, "Implementation references")}</>;
    case "test-cases":
      return <>
        <p>{card.setup}</p>
        <ol className="list-decimal space-y-3 pl-5">{card.steps.map(([action, expected]) =>
          <li key={action}>{action}<p><strong>Expected</strong> · {expected}</p></li>)}</ol>
        <p>{card.scope}</p>
        {result && source(card.testSource, "Automated test source")}
      </>;
    case "test-results":
      return <Result candidate={candidate} hostLink={hostLink} />;
  }
}

export function CandidateCard({ candidate, tab, hostLink }) {
  return <>
    <Identity candidate={candidate} hostLink={hostLink} />
    <Detail tab={tab} candidate={candidate} hostLink={hostLink} />
    {candidate.documents?.[tab] && <a className="underline" {...hostLink(
      "/issues/" + candidate.card.issue + "#document-" + candidate.documents[tab]
    )}>Open the recorded decision and supporting material</a>}
  </>;
}
