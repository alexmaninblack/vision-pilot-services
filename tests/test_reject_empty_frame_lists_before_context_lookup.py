# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline Assessment service-loop regression for VP-TC-03 and VP-TC-07."""

import json
from pathlib import Path
import signal
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, MagicMock, Mock, call, patch

import fixtures as f
from vision_assessment import __main__ as service
from vision_assessment.core import Assessment
from vision_common import protocol as p


class EmptyFrameListTests(unittest.TestCase):
    def run_service(self, updates, matching_context):
        root = MagicMock(spec=Path)
        (root / "service-manifest.json").read_bytes.return_value = b'{"version":"0.1.0"}'

        algorithm = Mock()
        core = Assessment(algorithm, epoch=f.uid(5), clock=lambda: 1.0, service_version="0.1.0")
        process = Mock(wraps=core.process)
        reader, context_reader, publisher = Mock(), Mock(), Mock()
        remaining = iter(updates)

        def read(operation, **kwargs):
            if operation == "status":
                return None
            self.assertEqual(operation, "latest")
            return next(remaining)

        reader.request.side_effect = read
        context_reader.request.return_value = matching_context
        clients = {
            "perception-read": reader,
            "context-read": context_reader,
            "assessment-publish": publisher,
        }

        stop = Mock(spec=threading.Event)
        stop.is_set.side_effect = [False] * len(updates) + [True]
        diagnostic = Mock()
        traffic = Mock()
        traffic.attach_mock(reader.request, "read")
        traffic.attach_mock(context_reader.request, "context")
        traffic.attach_mock(process, "process")
        traffic.attach_mock(publisher.request, "publish")
        traffic.attach_mock(diagnostic, "diagnostic")
        traffic.attach_mock(stop.wait, "wait")

        with (
            patch.object(service, "sys", SimpleNamespace(platform="linux")),
            patch.object(service, "os", SimpleNamespace(
                uname=lambda: SimpleNamespace(machine="aarch64"), getuid=lambda: 1000
            )),
            patch.object(service, "Path", return_value=root),
            patch.object(service, "Native", return_value=algorithm),
            patch.object(service, "Assessment", return_value=SimpleNamespace(process=process)) as factory,
            patch.object(service, "Client", side_effect=clients.__getitem__),
            patch.object(service, "signal", SimpleNamespace(
                SIGTERM=signal.SIGTERM, SIGINT=signal.SIGINT, signal=Mock()
            )),
            patch.object(service, "threading", SimpleNamespace(Event=lambda: stop)),
            patch.object(service, "print", diagnostic, create=True),
        ):
            self.assertEqual(service.main(), 0)

        factory.assert_called_once_with(algorithm, service_version="0.1.0")
        algorithm.close.assert_called_once_with()
        algorithm.update.assert_not_called()
        return [event for event in traffic.mock_calls if event.args != ("status",)]

    def test_empty_frames_are_rejected_and_the_valid_pair_matches_control(self):
        valid = f.perception(sequence=3, current=4)
        context = f.context(current=4)
        empty_first = dict(f.perception(sequence=1, current=2), frames=[])
        empty_second = dict(f.perception(sequence=2, current=3), frames=[])
        empty_after_success = dict(f.perception(sequence=4, current=5), frames=[])

        control = self.run_service([valid], context)
        self.assertEqual(len(control), 4)
        self.assertEqual(control[-1][0], "publish")
        publication = control[-1].kwargs["value"]
        p.assessment(publication)
        self.assertEqual(publication["input"]["sequence"], valid["producer"]["sequence"])
        self.assertEqual(publication["frames"], valid["frames"])
        self.assertEqual(publication["state"], "WARMING")
        self.assertEqual(publication["reason"], "FIRST_INPUT")
        self.assertEqual(control, [
            call.read("latest", after=None),
            call.context("context", binding=valid["binding"], frame=valid["frames"][-1]),
            call.process(valid, context),
            call.publish("publish", value=publication),
        ])

        recovery = self.run_service([empty_first, empty_second, valid, empty_after_success], context)
        self.assertEqual(recovery, [
            call.read("latest", after=None),
            call.diagnostic(ANY, flush=True),
            call.wait(0.1),
            call.read("latest", after=empty_first["producer"]),
            call.wait(0.1),
            call.read("latest", after=empty_second["producer"]),
            *control[1:],
            call.read("latest", after=valid["producer"]),
            call.diagnostic(ANY, flush=True),
            call.wait(0.1),
        ])
        self.assertEqual(
            [json.loads(event.args[0]) for event in recovery if event[0] == "diagnostic"],
            [{"state": "UNAVAILABLE", "reason": "PAIR_INVALID"}] * 2,
        )


if __name__ == "__main__":
    unittest.main()
