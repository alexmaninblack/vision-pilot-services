<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Offline Perception camera pair diagnostic

US1.1/U1 lets a Vision Pilot engineer identify the saved frame with the largest
camera-to-simulation time offset. It traces VP-UC-01, VP-RQ-01,
`perception-input-and-models` and VP-TC-01. Service and model contracts preserve
VP-RQ-02. Its full text was unavailable.

Pass a decoded result to `vision_perception.camera_pair_diagnostic.diagnose`.
The helper validates the full DTO with `vision_common.protocol.perception` (FR1),
compares exact integer magnitudes of `sensorSimulationTimeNs - simulationTimeNs`
and returns a fresh dictionary with the original integer `frame` and integer
`offsetNs`. First in pair order wins ties (FR2–FR4). Frames 41/42 at +2/-5 ms
yield `{"frame": 42, "offsetNs": 5000000}`.

Validator exceptions, including model-number `OverflowError`, yield no answer.
Retry with a corrected DTO. Calls are stateless and leave inputs unchanged
(FR5). The helper needs no live resources, inference, publication or service
integration (FR6, NFR1). Verifying digests requires the original JPEGs. Live
timing and TensorRT versus CPU runtime behavior are outside the offline check.

## Offline verification

Run the synthetic unittest from the repository root.

```sh
PYTHONPATH=common:apps/perception python -m unittest discover -s tests -p test_camera_pair_diagnostic.py
```

| Checks | Expected results |
| --- | --- |
| P01–P06 | Both signs and winners, first-frame ties, exact precision above 2⁵³. |
| P07–P09 | Integer endpoints, inclusive 75 ms mismatch and 80–120 ms cadence, and nullable outputs remain valid. |
| E01–E05, R01–R03 | Existing errors propagate. Inputs stay equal, fresh answers agree on repeat and after errors. |
| C01–C02 | Offline guards hold, round-trip bytes match and all existing service, validator and message files are byte-identical. |
| C03 | Main fails the module assertion. Candidate suites pass. QA and review log the same revision, commands, counts and limits (NFR2, NFR3). |
