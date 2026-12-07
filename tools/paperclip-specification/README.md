<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Vision Pilot Specification tab

The tab reads one Assessment recovery scenario from a clean Git clone and
displays the matching offline verification receipt. Specification text is
versioned in the Vision Pilot Services repository. The build binds the tab's
data to one Paperclip company and project. The installed Paperclip release
authorizes plugin routes at company level, so the pilot additionally requires
the signed-in user to be the selected project's decision owner.

## Build from a clean clone

Run the [offline verification](../../README.md#assessment-recovery-specification)
from the clone first. Set `receipt_dir` to the directory containing the new
`VP-TC-07.json`; set `vision_company_id` and `vision_project_id` to the UUIDs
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

The image is Paperclip v2026.1202.0. The build uses its SDK and bundler. It
requires a passing receipt for the same commit, source specification and
check source. Commit identifiers and test logs are available within the tab.

## Install in Paperclip

Place the built package in the instance's persistent Paperclip volume at an
operator-selected path. In **Settings → Plugins**, install it by the absolute
path visible inside the Paperclip container, or use the instance admin API
with `isLocalPath` set to `true`. Sign in as the Vision Pilot decision owner
and open **Projects → Vision Pilot → Specification**. Open **Run details and
log** and compare the displayed commit and check count with `VP-TC-07.json`.

The tab is read-only. Replaying a test or approving a baseline is a separate
action. The offline result covers source behavior with synthetic inputs and a
stubbed algorithm. Stand qualification is tracked independently.
