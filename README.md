<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Vision Pilot Services

Two independent Linux ARM64 Aos applications for the separate SDV Vision VM:
Perception runs AutoDrive/AutoSteer/AutoSpeed; Assessment performs time-aware
fusion and shadow interpretation. They consume native platform resources,
not CARLA or vehicle-control interfaces. Results never actuate the vehicle.

This feature checkout is under implementation, not a released or qualified
installer. Source/unit checks do not imply native or full API/UI acceptance.
The existing Brake/Tire Lab is outside its installation and data scope.

## Source checks

Use Python 3.12 or newer and NumPy for isolated array fixtures. In a fresh
checkout, prepare its local test environment once; models, VM and simulator
are not required:

```sh
python3 -m venv .local/test-env
.local/test-env/bin/python -m pip install -r requirements-test.txt
.local/test-env/bin/python -B tools/check.py
```

Model/preprocessing tests use injected sessions and synthetic unit fixtures.
Real models and native identity/quota/IPC checks run only on the dedicated M4.
Weights and reusable ARM64 libraries are external digest-bound build inputs.

## Perception publication recovery

Both the module entry point and the buffered pipeline keep one local pending
flag per publisher lifetime. It starts clear. An attempted publication that
raises the existing rejection or transport error sets it; consecutive failed
attempts remain one episode. After the existing client validates the next
accepted publication, Perception emits one stdout JSON diagnostic with
`state=AVAILABLE`, `reason=PUBLICATION_RECOVERED` and the readable message
`Perception publication recovered`. Normal success is
silent. This notice reports publication acceptance, not overall service health.
Acceptance consumes the pending episode before the best-effort notice is
written. If stdout write or flush raises an I/O or closed-stream error, the
notice is not retried and does not create a publication failure or backoff;
the next normal acceptance stays silent. Only output errors are suppressed;
notice serialization remains outside this best-effort boundary.
The pipeline serializes each complete failure or recovery stdout record,
including newline and flush, under one shared output lock per run. The lock
covers output only; inference, publication, backoff and shutdown remain outside.
Each recovery record, including its newline, is sent in one write to a single
captured stdout stream, then that same stream is flushed; absent stdout is
skipped. A malfunctioning sink can still lose or truncate bytes within its own
write. Delivery is not guaranteed and recovery notices are not retried.

Capture, duplicate-pair, calibration, preparation, inference and result-validation
errors before the publish call neither begin nor consume an episode. A recovery
publishes the fresh capture pair being processed, retaining both capture IDs,
the capture-specific Exchange epoch, producer sequence and original model/DTO
fields. Failed payloads are never replayed. Recovery adds no retry, wait, worker,
persistent state or transport field; existing failure diagnostics and shutdown
drain remain in place. A new publisher lifetime starts clear.

The focused VP-UC-01 / VP-RQ-02 / VP-TC-02 tests exercise both actual loops,
including eight distinct pairs across two outage episodes, real client response
validation with synthetic transport, and retained VP-TC-01 camera admission.
Run with the already prepared isolated test environment:

```sh
PYTHONPATH=common:apps/perception:tests .local/test-env/bin/python -B -m unittest discover -s tests -p test_publication_recovery.py -v
```

## Ownership and dependencies

`common/` contains strict shared DTOs; `apps/perception/` owns inference;
`apps/assessment/` owns upstream fusion/shadow planning. Separate native release
profiles and quotas are delivery gates, not an already qualified package here.
`dependencies/` pins the accepted contract
and upstream source; `third_party/` preserves selected Apache-2.0 sources.
There is no ROS, CUDA, GUI, vehicle output adapter or continuous recording.

The integration repository owns selected-source enrollment and complete Lab
qualification. The vehicle platform owns Camera Access and the internal OEM
exchange adapter; neither application receives its TLS credentials.
