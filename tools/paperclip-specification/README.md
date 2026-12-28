<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Vision Pilot project tabs

The plugin shows the Perception and Assessment component draft in five project
tabs after **Budget**. Follow **Use Cases → Requirements → Design → Test Cases
→ Test Results** and use related-record links to move in either direction.
Each record has a direct URL. The former **Specification** URL opens **Use
Cases**. The [component draft](../../specification/component-requirements-draft.json)
records the source revisions from SDV-2. Display and recovery on the Pi and M4
are system scenarios linked from the component boundary.

Each Requirements card states the inputs, required behavior, and observable
result. The related-record links open the use case, design, and test procedure.
Each Design card renders a Git document with component responsibilities,
interfaces, and behavior. Its code links are grouped under **Implementation
references**. Each Test Cases card renders a procedure with setup, steps,
expected results, and pass criteria. **Reference fixtures** are expandable
for planned cases. VP-TC-07 also provides **Run instructions** and **Automated
test source**. Its original offline result is shown in Test Results. The
other seven cases are planned, and the full Jetson package qualification
is separate.

In [specification](../../specification/), a design document is named
`<design-id>-design.md` and a test procedure is named after its lower-case
test ID, for example `vp-tc-07.md`. The catalog supplies the IDs and links.
The build requires a readable document for every Design and Test Cases card.

Specification text is versioned in the Vision Pilot Services repository.
The build binds the data to one Paperclip company and project. The installed
Paperclip release authorizes plugin routes at company level, so the pilot also
requires the signed-in user to be the selected project's decision owner.

**Baseline review history** on all five tabs explains the scope of the
import and opens the retained VP-TC-07 result. **Demo stand integration**
in Use Cases and Design explains the system boundary. The specification
stays Draft. A new company receives no Board decision or hardware evidence.
Issue numbers such as SDV-2 are local to a company and can be reused.

Leave `SDV_VISION_HISTORY` unset for a recovery installation. Only the
original operator can opt into direct document links at build time by
supplying a private JSON object with `companyId`, `projectId` and `issueId`
UUIDs. Keep these values outside Git. The viewer checks the signed-in
user's access, the original task, all five source revisions and each
target document before offering a link. Missing or stale records retain
the portable explanation. No lookup uses the issue number.

The recovery installer sets `SDV_VISION_SOURCE_CHECKOUT` to the clean
checkout that produced the receipt. The viewer has a separate Git tree
pin. Normal builds use the checkout containing this tool.

## Inspect a proposed change

| Change | Baseline context | Product evidence |
| --- | --- | --- |
| [SDV-197](../../specification/candidates/sdv-197.json) | Camera timing in a saved pair · VP-RQ-01 and VP-TC-01 | [Draft 17](https://github.com/alexmaninblack/vision-pilot-services/pull/17) · `772491f78` |
| [SDV-205](../../specification/candidates/sdv-205.json) | AutoSpeed counts in a saved result · VP-RQ-02 and VP-TC-02 | [Draft 18](https://github.com/alexmaninblack/vision-pilot-services/pull/18) · `6f3e52a1a` |

Both use VP-UC-01 and the Perception design. Each has a separate QA run,
even though the pass counts are equal. SDV-197 is a direct delivery.
SDV-205 includes a correction and a second review. Both remain proposals.

The [SDV-205 proposal](../../specification/candidates/sdv-205.json) describes
how to count AutoSpeed detections in a saved result. With its receipt
included, select **SDV-205** in any tab. Follow the links at the bottom of
the card to the other four views or the related baseline record. From
**Test Results**, open the report and log, the original finding, the
correction, QA and independent review. The title panel links to the product
commit, the published specification and the PR.

The delivery used specification `edcc0612`. GitHub snapshot `356b5bf8`
has the same Git tree, `3e0b3eabb0c7066570e1dd9dd0b872edbf3e3fb0`.
The proposal adds a diagnostic rule that consumes the published result.
VP-RQ-02 still describes publication. VP-TC-02 stays planned. The synthetic
diagnostic checks do not qualify the full procedure or the installed system.

### Prepare an offline evidence snapshot

Keep the delivery archive, exported receipt and PR observation outside Git.
Use Node 24 or later. Set `change_dir` to the archived coordinator change
directory containing `request.json`, `pins.json`, `signed/` or `revision/signed/`,
`completion.json` and `returned.json`. Set `receipt_dir` to a private
directory on the external SSD. Run from the repository root with the
reviewed Git object and its parent available locally. For the original
SDV-205 example the reviewed object is
`6f3e52a1aafd3467257b1c9a51564e03b0e048a2`.

```sh
node --test tools/paperclip-specification/candidates.test.mjs
node tools/paperclip-specification/collect-candidate.mjs "$change_dir" SDV-205 \
  > "$receipt_dir/SDV-205.json"
```

The exporter checks the parent, product tree, changed files, log hashes,
test counts, distinct QA and review runs, publication and return links.
Only the selected fields leave the archive. Compare the printed SHA-256
with the reviewed proposal. The build rejects any receipt with different
bytes. Treat a mismatch as a new review, even when the issue ID is unchanged.
The receipt identifies Paperclip document revisions. It does not contain
the full report, comments or test log. Opening them requires access to the
original Paperclip account and project.

For an offline archive, optionally capture PR status with a read-only
GitHub request. The snapshot is valid at the recorded time. Live feeds
can instead use the automatic check described below.

```sh
gh api repos/alexmaninblack/vision-pilot-services/pulls/18 \
  --jq '{number,url:.html_url,head:.head.sha,base:.base.ref,draft,state,merged}' \
  | jq -e --arg at "$(date -u +%FT%TZ)" '. + {observedAt:$at}' \
  > "$receipt_dir/SDV-205.json.pr.json"
```

Append `/receipt/SDV-205.json` after the project ID in the build command
below to include this proposal. Omitting all candidate paths builds the
original baseline view. An absent PR observation leaves the current head
unknown. A different observed head shows a warning on every proposal card
and keeps the result attached to the original commit and QA run. A merge
alone supplies no installation evidence.

## Follow coordinator deliveries in staging

Use the **Auto** conversation for a direct, plain-text request from the
project owner. A leading Markdown quote marker makes a request read-only.
Previewing a request does not assign work. A draft requires explicit
intent and its own DCO decision.

All five tabs use the same delivery state. **Analysis delayed** means
the original process has more time to finish. **Delivery paused** means
that a hold or failed exit prevents a verified result. Open the coordinator
task for the next step. A private reservation during engineering is active
only when it is the same file as the handoff receipt for this task and
message. Identical text in a separate file still counts as a hold.

**Technical review** follows the native pause for delegated decisions.
**Awaiting sign-off** refers to the parent task's DCO request, including
after a correction. Only its matching response can change that status.
Sign-off alone does not establish a test result. The reviewed commit,
fresh checks and coordinator return must still pass the evidence checks.

Start with a private staging directory on the SSD. The host supplies a
read-only archive root and a trusted, complete task index for the selected
project. The index contains `binding.companyId` and `binding.projectId`.
Set `discoverFrom` to the first issue number in scope to follow new
deliveries automatically. The archive must be private to this instance.
Automatic discovery waits for the coordinator's project binding before
showing any data. For example, 197 includes SDV-197 and later bound tasks.

The host can also supply `tasks` for earlier visibility before the
technical handoff. Each task has `companyId`, `projectId`, `id` (the change folder
UUID) and `identifier` (the Paperclip issue key). A task may also carry
`observation` with the PR metadata described above. Keep the index outside
Git. Explicit entries take precedence over discovery. A partial index
cannot remove a verified run. Run only one writer per staging directory.

### Compare the PR head with the verified commit

Set `"checkPullHeads": true` alongside `binding` in the host index.
The account running the feed needs the GitHub CLI (`gh`) signed in to
`github.com` with read access to Vision Pilot Services. Keep that access
on the host. The Paperclip container and browser receive only the PR
metadata. Leaving the option off preserves offline operation.

For both indexed and discovered deliveries, the host uses the PR number
in the verified receipt. It reads the PR from the fixed repository,
checks its identity and target branch, and compares the full HEAD SHA
with the tested commit. This supersedes any static PR observation.
All five tabs share the result and UTC check time.

- **HEAD matches verified commit** means the two revisions matched at
  the displayed time. The check does not establish installation status.
- **HEAD differs from verified commit** links to the new revision. The
  original QA and review apply only to the tested commit.
- **HEAD check unavailable** means the lookup failed or returned an
  unexpected identity or target. A previous comparison is historical.
  The original evidence and updates for other tasks remain available.

The host rechecks open PRs on the first scan after one minute, closed
PRs after 30 minutes and failed lookups after five minutes. It shares
one lookup per PR across records and caches it in the private feed.
Each scan handles up to six due PRs, two at a time. Remaining PRs wait
for a later scan. New deliveries need no per-task configuration.

### Run the feed

```sh
node tools/paperclip-specification/sync-deliveries.mjs \
  "$change_archive" "$project_index" "$staging_dir" --watch
```

Omit `--watch` for one event. The watcher checks the index and archive
every 15 seconds. The collector reads Git objects from the archived
candidate checkout when present. It never runs project code. The writer
replaces `delivery.json` atomically only after validating the full update.
Keep this file private. The plugin worker looks for it next to its packaged
`snapshot.json` after checking the project and decision owner. Without the
file, the packaged snapshot still works. A visible tab checks for updates
every 15 seconds. Publishing a staging file into a running instance is a
separate operator action.

| Evidence available | What appears in the five tabs |
| --- | --- |
| Registered delivery with one baseline trace | English proposal, acceptance criteria and a pending result |
| Reviewed design for the same request and requirements revision | User story, design decision and links to the recorded material |
| Signed checks, QA and separate review, draft PR and coordinator return | Offline result bound to the reviewed commit and QA run |

New requests need no per-task plugin edit. A curated card, when present,
must match its original receipt digest. Unmapped multi-target changes,
unknown specification revisions and conflicting evidence stop the update.
An earlier proposal URL follows its verified result. An older reviewed
commit keeps its own identity when the PR moves. A new review of a
different product revision requires a distinct evidence record.

## Build from a clean clone

Run the [offline verification](../../README.md#assessment-recovery-specification)
from the clone first or use a retained receipt when only the viewer, its
documentation, or the component draft catalog have changed. Set `receipt_dir`
to the directory containing `VP-TC-07.json`. Set `vision_company_id` and
`vision_project_id` to the UUIDs from your Vision Pilot project. Set
`vision_plugin_dir` to an empty staging directory on the external SSD. Run from
the clone root.

```sh
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD:/repo:ro" -v "$receipt_dir:/receipt:ro" \
  -v "$vision_plugin_dir:/out" \
  --entrypoint node \
  ghcr.io/paperclipai/paperclip@sha256:ab6ee18e02ff5ea985339753dff3c1d5aec0318f1024be8e450d6f5ea71c0c57 \
  /repo/tools/paperclip-specification/build.mjs /receipt/VP-TC-07.json /out \
  "$vision_company_id" "$vision_project_id"
```

The image is Paperclip v2026.1202.0. The build uses its SDK and bundler. The
passing receipt must match the source specification and check source. An
older receipt must come from an ancestor commit with identical repository
contents outside the viewer, root README, imported draft catalog, candidate
JSON records, and the readable card documents above. The receipt still
binds the exact executable Assessment recovery specification and test
source. The build checks that
the catalog links the same requirement and test case. Test Results shows the
original tested commit and log.

## Install in Paperclip

Place the built package in the instance's persistent Paperclip volume at an
operator-selected path. In **Settings → Plugins**, install it by the absolute
path visible inside the Paperclip container, or use the instance admin API
with `isLocalPath` set to `true`. To replace a local version, keep the old
package directory and use Paperclip's uninstall without purge before installing
the new package. Sign in as the Vision Pilot decision owner and open
**Projects → Vision Pilot → Use Cases**. Follow the links to **Test Results**,
open **Run details and log**, and compare the commit and check count with
`VP-TC-07.json`.

The views are read-only. Replaying a test or approving a baseline is a separate
action. The offline result covers source behavior with synthetic inputs and a
stubbed algorithm. Stand qualification is tracked independently.
