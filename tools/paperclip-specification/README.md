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

Test Cases shows the eight expected checks and their source fixtures. The
single retained VP-TC-07 run is shown in Test Results. The other seven test
cases are planned, and the full Jetson package qualification is separate.

Assessment Recovery and VP-TC-07 render the English
[design](../../specification/assessment-recovery-design.md) and
[test procedure](../../specification/vp-tc-07.md) directly in their cards. The
design shows responsibilities and state transitions. The test case shows setup,
steps, and expected results. Code references, test source, and the command to
replay the check are available in separate expandable sections.

Specification text is versioned in the Vision Pilot Services repository.
The build binds the data to one Paperclip company and project. The installed
Paperclip release authorizes plugin routes at company level, so the pilot also
requires the signed-in user to be the selected project's decision owner.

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
contents outside the viewer, root README, imported draft catalog, and the two
readable notes above. The receipt still binds the exact executable Assessment
recovery specification and test source. The build checks that the catalog
links the same requirement and test case. Test Results shows the original
tested commit and log.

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
