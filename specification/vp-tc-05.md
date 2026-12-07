<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Assessment publishes advisory planning data with complete vehicle
inputs and withholds plan values when a required vehicle input is unavailable.

### Setup

Use a matched reference that yields a valid path, lead estimate, and plan
with known steering and acceleration values. Warm Assessment with matched
inputs. Prepare the release resource manifest for the Assessment version
under review for the interface check.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Complete inputs | Supply the reference capture with matching calibration, vehicle dynamics, and vehicle profile. Read the plan and scene estimates. | The plan is valid and carries the expected steering and acceleration. Path and lead estimates keep their own validity. |
| Dynamics unavailable | In a fresh trial, repeat the reference with vehicle dynamics marked unavailable. Preserve the matching calibration and vehicle profile. | The plan is invalid, and steering and acceleration are unset. The valid reference path and lead estimates remain available. |
| Vehicle profile unavailable | In another fresh trial, repeat the reference with the vehicle profile marked unavailable. Preserve the matching calibration and dynamics. | The plan is invalid, and steering and acceleration are unset. The valid reference path and lead estimates remain available. |
| Release interface | Inspect the release resource bindings and locate the output carrying the plan. | The plan is exposed through the assessment data interface as advisory data. The Assessment bindings expose no actuation writer. |

### Pass criteria

The reference plan is available with complete inputs. Both incomplete-input
trials suppress the plan and preserve valid scene estimates. The release
bindings match the advisory interface.
