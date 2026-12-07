<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Vision Pilot project tabs

The plugin shows one Assessment recovery scenario in five project tabs after
**Budget**. Follow **Use Cases → Requirements → Design → Test Cases → Test
Results** and use the related-record links to move in either direction. Each
record has a direct URL. The former **Specification** URL opens **Use Cases**.

Specification text is versioned in the Vision Pilot Services repository.
The build binds the data to one Paperclip company and project. The installed
Paperclip release authorizes plugin routes at company level, so the pilot also
requires the signed-in user to be the selected project's decision owner.

## Build from a clean clone

Run the [offline verification](../../README.md#assessment-recovery-specification)
from the clone first or use a retained receipt when only the viewer and its
documentation have changed. Set `receipt_dir` to the directory containing
`VP-TC-07.json`. Set `vision_company_id` and `vision_project_id` to the UUIDs
from your Vision Pilot project. Set `vision_plugin_dir` to an empty staging
directory on the external SSD. Run from the clone root.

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
contents outside the viewer and root README. Test Results shows the original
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
