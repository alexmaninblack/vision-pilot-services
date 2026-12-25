// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import manifest from "./manifest.js";

// Each tab gets the same immutable identity. Baseline links remain separate
// from verification ownership, including when a candidate links to a test.
export function addCandidates(records, candidates, render) {
  const tabs = manifest.ui.slots;
  for (const candidate of candidates) {
    const { card, id } = candidate;
    for (const { id: tab, displayName } of tabs) {
      const related = tabs.filter((slot) => slot.id !== tab).map((slot) => ({ tab: slot.id, id }));
      const origin = tab === "test-results" ? "test-cases" : tab;
      const baseline = records[origin].find((record) => record.id === card.trace[origin]);
      related.push({ tab: origin, id: baseline.id });
      if (origin === tab) baseline.related.push({ tab, id });
      records[tab].push({
        id, title: card.title, label: card.issue + " · " + (candidate.paused ? "Paused" : tab === "test-results" ?
          (candidate.result ? "Offline evidence" : "Awaiting evidence") : "Proposed"),
        reference: card.issue + " · " + displayName, related,
        content: render(candidate, tab),
      });
    }
  }
}
