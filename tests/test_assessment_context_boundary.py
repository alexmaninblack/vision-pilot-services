# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline Assessment recovery through the real loop, client and framing."""

import io
import json
from pathlib import Path
import struct
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import fixtures as f
from vision_assessment import __main__ as service
from vision_common import client, ipc, protocol as p


EXCHANGE_EPOCH = f.uid(9)


def packet(value):
    payload = json.dumps(value, separators=(',', ':')).encode('utf-8')
    return struct.pack('!I', len(payload)) + payload


def reply(state, payload=None, *, reason='CURRENT'):
    envelope = dict(schemaVersion=1, exchangeEpoch=EXCHANGE_EPOCH, state=state, reason=reason)
    return packet(envelope) + (packet(payload) if payload is not None else b'')


class RequestBuffer(io.BytesIO):
    recv = io.BytesIO.read

    def settimeout(self, _seconds):
        pass


class MemorySocket:
    def __init__(self, exchange):
        self.exchange = exchange
        self.outgoing = RequestBuffer()
        self.incoming = None

    def __enter__(self):
        return self

    def __exit__(self, *_exception):
        pass

    def settimeout(self, _seconds):
        pass

    def connect(self, path):
        self.role = Path(path).parent.name

    def send(self, data):
        return self.outgoing.write(data)

    def recv(self, size):
        if self.incoming is None:
            self.outgoing.seek(0)
            deadline = time.monotonic() + 2
            request = ipc.receive(self.outgoing, deadline, p.MAX_REQUEST)
            value = None
            if request['operation'] == 'publish':
                value = ipc.receive(self.outgoing, deadline)
            self.incoming = io.BytesIO(self.exchange(self.role, request, value))
        return self.incoming.read(size)


class AssessmentContextBoundaryTests(unittest.TestCase):
    def run_stream(self, replies=None, *, captures=range(2, 7)):
        replies = replies or {}
        self.publish_requests = {}
        self.effects = {}
        self.diagnostics = []
        self.validation_errors = {}
        native = Mock()
        native.update.return_value = dict(
            lead=dict(
                valid=True, present=False, distanceMetres=None,
                relativeSpeedMps=None, distanceStddevMetres=None,
            ),
            path=dict(
                valid=True, points=[[1.0, 0.0], [2.0, 0.0]],
                crossTrackMetres=0.0, yawRadians=0.0, curvaturePerMetre=0.0,
            ),
            plan=dict(valid=True, accelerationMps2=0.0, steeringRadians=[0.0]),
        )
        stream = iter(captures)
        capture = None

        def advance():
            nonlocal capture
            if capture is not None:
                self.effects[capture] = (native.reset.call_count, native.update.call_count)
                native.reset_mock()
            capture = next(stream, None)
            return capture is None

        def exchange(role, request, value):
            operation = request['operation']
            if operation == 'context':
                self.assertEqual(role, 'context-read')
                self.assertEqual(request['binding'], f.binding())
                self.assertEqual(request['frame'], f.frame(capture))
            if operation == 'publish':
                self.assertEqual(role, 'assessment-publish')
                self.assertNotIn(capture, self.publish_requests)
                self.publish_requests[capture] = value
            override = replies.get((capture, role, operation))
            if isinstance(override, OSError):
                raise override
            if override is not None:
                return override
            if operation == 'latest':
                self.assertEqual(role, 'perception-read')
                return reply('RESULT', f.perception(capture - 1, capture))
            if operation == 'context':
                return reply('CONTEXT', f.context(capture))
            return reply({'status': 'STATUS', 'publish': 'ACCEPTED'}[operation])

        validate = p.validate

        def observe_validation(message):
            try:
                return validate(message)
            except p.Invalid as error:
                self.validation_errors[capture] = error
                raise

        def log(line, *, flush):
            self.assertTrue(flush)
            self.diagnostics.append((json.loads(line), sys.exc_info()[1]))

        stop = Mock()
        stop.is_set.side_effect = advance
        root = MagicMock()
        (root / 'service-manifest.json').read_bytes.return_value = b'{"version":"0.1.0"}'
        platform = SimpleNamespace(
            uname=lambda: SimpleNamespace(machine='aarch64'), getuid=lambda: 1000,
        )
        with (
            patch.object(service, 'Path', return_value=root),
            patch.object(service, 'sys', SimpleNamespace(platform='linux')),
            patch.object(service, 'os', platform),
            patch.object(service, 'threading', SimpleNamespace(Event=lambda: stop)),
            patch.object(service, 'signal', Mock()),
            patch.object(service, 'Native', return_value=native),
            patch.object(service, 'print', side_effect=log, create=True),
            patch.object(client.socket, 'socket', side_effect=lambda *_: MemorySocket(exchange)),
            patch.object(p, 'validate', side_effect=observe_validation),
        ):
            self.assertEqual(service.main(), 0)
        native.close.assert_called_once_with()

    def assert_result(self, capture, state, reason):
        result = self.publish_requests[capture]
        self.assertEqual((result['state'], result['reason']), (state, reason))
        raw = f.perception(capture - 1, capture)
        self.assertEqual(result['binding'], raw['binding'])
        self.assertEqual(result['frames'], raw['frames'])
        self.assertEqual(result['input'], dict(
            raw['producer'], modelProfile=raw['modelProfile'],
            preprocessingProfile=raw['preprocessingProfile'],
        ))
        for estimate in ('path', 'lead', 'plan'):
            self.assertIs(result[estimate]['valid'], state == 'AVAILABLE')

    def assert_warmed(self):
        self.assert_result(2, 'WARMING', 'FIRST_INPUT')
        self.assertEqual(self.effects[2], (1, 0))
        self.assert_result(3, 'AVAILABLE', 'CURRENT')
        self.assertEqual(self.effects[3], (0, 1))

    def assert_recovery(self, capture):
        self.assert_result(capture, 'WARMING', 'INPUT_RECOVERED')
        self.assertEqual(self.effects[capture], (1, 0))
        self.assert_result(capture + 1, 'AVAILABLE', 'CURRENT')
        self.assertEqual(self.effects[capture + 1], (0, 1))

    def assert_rejection(self, capture):
        self.assertNotIn(capture, self.publish_requests)
        self.assertEqual(self.effects[capture], (1, 0))

    def assert_diagnostics(self, *reasons):
        self.assertEqual(
            [message for message, _ in self.diagnostics],
            [dict(state='UNAVAILABLE', reason=reason) for reason in reasons],
        )

    def test_malformed_context_resets_and_preserves_validation_exception(self):
        bad_digest = f.context(4)
        bad_digest['frame']['sha256'] = 'invalid'
        missing_digest = f.context(4)
        del missing_digest['frame']['sha256']
        unknown_field = f.context(4)
        unknown_field['frame']['unexpected'] = True
        cases = (
            ('bad digest', bad_digest, 'DIGEST_INVALID'),
            ('missing digest', missing_digest, 'FIELDS_INVALID'),
            ('unknown field', unknown_field, 'FIELDS_INVALID'),
        )
        for name, context, reason in cases:
            with self.subTest(case=name):
                self.run_stream({(4, 'context-read', 'context'): reply('CONTEXT', context)})
                self.assert_warmed()
                self.assert_rejection(4)
                self.assert_diagnostics(reason)
                self.assertIs(self.diagnostics[0][1], self.validation_errors[4])
                self.assert_recovery(5)

    def test_consecutive_malformed_context_keeps_recovery_pending(self):
        replies = {}
        for capture in (4, 5):
            context = f.context(capture)
            context['frame']['sha256'] = 'invalid'
            replies[capture, 'context-read', 'context'] = reply('CONTEXT', context)
        self.run_stream(replies, captures=range(2, 8))
        self.assert_warmed()
        for capture in (4, 5):
            self.assert_rejection(capture)
            self.assertEqual(str(self.validation_errors[capture]), 'DIGEST_INVALID')
        self.assert_diagnostics('DIGEST_INVALID')
        self.assertIs(self.diagnostics[0][1], self.validation_errors[4])
        self.assert_recovery(6)

    def test_explicit_context_unavailability_retains_recovery(self):
        self.run_stream({(4, 'context-read', 'context'): reply('UNAVAILABLE')})
        self.assert_warmed()
        self.assert_result(4, 'UNAVAILABLE', 'CONTEXT_UNAVAILABLE')
        self.assertEqual(self.effects[4], (1, 0))
        self.assert_diagnostics()
        self.assert_recovery(5)

    def test_wrong_capture_retains_rejection_and_recovery(self):
        self.run_stream({(4, 'context-read', 'context'): reply('CONTEXT', f.context(3))})
        self.assert_warmed()
        self.assert_rejection(4)
        self.assert_diagnostics('CONTEXT_CAPTURE_MISMATCH')
        self.assert_recovery(5)

    def test_valid_traffic_preserves_temporal_boundaries(self):
        self.run_stream(captures=(2, 3, 4, 14, 25, 26))
        self.assert_warmed()
        for capture in (4, 14, 26):
            self.assert_result(capture, 'AVAILABLE', 'CURRENT')
            self.assertEqual(self.effects[capture], (0, 1))
        after_gap = self.publish_requests[25]
        self.assertEqual(after_gap['state'], 'WARMING')
        self.assertEqual(after_gap['frames'][-1], f.frame(25))
        for estimate in ('path', 'lead', 'plan'):
            self.assertIs(after_gap[estimate]['valid'], False)
        self.assertEqual(self.effects[25], (1, 0))
        self.assert_diagnostics()

    def test_other_read_failures_leave_tracking_intact(self):
        invalid_envelope = packet(dict(
            schemaVersion=1, exchangeEpoch=EXCHANGE_EPOCH, state='CONTEXT',
        )) + packet(f.context(4))
        invalid_other_kind = f.perception(3, 4)
        del invalid_other_kind['models']
        cases = (
            ('context', invalid_envelope, 'FIELDS_INVALID'),
            ('context', reply('REJECTED', reason='DIGEST_INVALID'), 'DIGEST_INVALID'),
            ('context', reply('CONTEXT', f.perception(3, 4)), 'EXCHANGE_KIND_INVALID'),
            ('context', reply('CONTEXT', invalid_other_kind), 'FIELDS_INVALID'),
            ('context', reply('CONTEXT', f.context(4))[:-1], 'IPC_TRUNCATED'),
            ('context', OSError('synthetic socket failure'), 'RESOURCE_UNAVAILABLE'),
            ('status', reply('REJECTED', reason='FIELDS_INVALID'), 'FIELDS_INVALID'),
        )
        for operation, response, reason in cases:
            with self.subTest(operation=operation, reason=reason):
                self.run_stream({(4, 'context-read', operation): response})
                self.assert_warmed()
                self.assertNotIn(4, self.publish_requests)
                self.assertEqual(self.effects[4], (0, 0))
                self.assert_diagnostics(reason)
                self.assert_result(5, 'AVAILABLE', 'CURRENT')
                self.assertEqual(self.effects[5], (0, 1))

    def test_wrong_role_is_denied_before_opening_a_socket(self):
        with patch.object(client.socket, 'socket') as socket_factory:
            with self.assertRaisesRegex(p.Invalid, '^RESOURCE_OPERATION_DENIED$'):
                client.Client('perception-read').request(
                    'context', binding=f.binding(), frame=f.frame(4),
                )
        socket_factory.assert_not_called()

    def test_publication_rejection_keeps_tracking_intact(self):
        self.run_stream({
            (4, 'assessment-publish', 'publish'): reply('REJECTED', reason='DIGEST_INVALID'),
        })
        self.assert_warmed()
        self.assert_result(4, 'AVAILABLE', 'CURRENT')
        self.assertEqual(self.effects[4], (0, 1))
        self.assert_diagnostics('DIGEST_INVALID')
        self.assert_result(5, 'AVAILABLE', 'CURRENT')
        self.assertEqual(self.effects[5], (0, 1))
