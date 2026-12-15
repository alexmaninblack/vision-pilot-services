# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""VP-UC-01 / VP-RQ-02 / VP-TC-02, with retained VP-TC-01 admission.

Run the actual independent publisher loops with synthetic inputs. Only process,
runtime and transport boundaries are replaced; no models, devices or sockets run.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import hashlib
from io import StringIO
import json
from threading import Event, Lock, get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import fixtures
import numpy as np
from vision_common import client, protocol as p
from vision_perception import __main__ as entry, pipeline
from vision_perception.preprocessing import chw
from vision_perception.runtime import Runtime


def pair(number):
    """Two different synthetic JPEG envelopes and capture identities per input."""
    images = [b'\xff\xd8\xff\xfe\x00\x04' + bytes((number, image)) +
              b'\xff\xc0\x00\x11\x08\x02\xd0\x05\x00\x03' +
              b'\x01\x11\x00' * 3 + b'\xff\xd9' for image in (1, 2)]
    frames = [fixtures.frame(2 * number - 1), fixtures.frame(2 * number)]
    for frame, raw in zip(frames, images):
        frame['sha256'] = hashlib.sha256(raw).hexdigest()
    return fixtures.binding(), frames, images


def action(number, *, error=None, outcome=None):
    return SimpleNamespace(number=number, pair=pair(number), error=error,
                           outcome=outcome, completed=Event())


def model_output(number):
    models = fixtures.perception()['models']
    models['autodrive']['distanceNormalized'] = number / 100.
    models['autosteer']['xp'] = [number / 100.] * 64
    models['autospeed']['detections'] = [dict(box=[0., 0., float(number), 1.],
        score=.9, classId=0, probabilities=[.9, .1, .1, .1])]
    return models, dict(total=float(number))


def calibration_view(binding, frames):
    return dict(schemaVersion=1, kind='calibration', binding=deepcopy(binding),
                frames=deepcopy(frames), calibration=dict(available=True, reason='CURRENT',
                    profile=fixtures.profile(), rawToModel=[[[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]] * 2,
                    resizedToVehicle=[fixtures.context()['calibration']['resizedToVehicle']] * 2))


class Stop:
    """Keep the production wait calls observable without intentional test sleeps."""
    def __init__(self):
        self.event = Event()
        self.waits = []

    def is_set(self):
        return self.event.is_set()

    def set(self):
        self.event.set()

    def wait(self, timeout):
        self.waits.append(timeout)
        return self.is_set()


class Diagnostics(StringIO):
    def __init__(self, events, notice_error=None, notice_exception=OSError):
        super().__init__()
        self.events = events
        self.notice_error = notice_error
        self.notice_exception = notice_exception
        self.notice_writes = 0
        self.notice_flushes = 0
        self.notice_flush_pending = False
        self.notice_chunks = []
        self.separate_notice_newline = False

    def write(self, text):
        if text.startswith('{'):
            value = json.loads(text)
            if value['reason'] == 'PUBLICATION_RECOVERED':
                self.notice_writes += 1
                self.notice_chunks.append(text)
                self.separate_notice_newline = not text.endswith('\n')
                if self.notice_error == 'write':
                    self.events.append(('diagnostic_error', 'write'))
                    raise self.notice_exception('Synthetic recovery stdout write failure')
                self.notice_flush_pending = True
            self.events.append(('log', value))
        elif text == '\n' and self.separate_notice_newline:
            self.separate_notice_newline = False
            if self.notice_error == 'newline':
                self.events.append(('diagnostic_error', 'newline'))
                raise OSError('Synthetic separate recovery newline failure')
        return super().write(text)

    def flush(self):
        if self.notice_flush_pending:
            self.notice_flush_pending = False
            self.notice_flushes += 1
            if self.notice_error == 'flush':
                self.events.append(('diagnostic_error', 'flush'))
                raise self.notice_exception('Synthetic recovery stdout flush failure')
        return super().flush()


def exercise(path, actions, *, real_client=False, camera=False, stop_in_publish=False,
             notice_error=None, notice_exception=OSError, serialization_error=False, stdout_absent=False):
    """Drive one lifetime with bounded events; keep attempts, accepts and logs apart."""
    module = entry if path == 'main' else pipeline
    stop = Stop()
    events, attempted, accepted, inferred, prepared = [], [], [], [], []
    diagnostics = Diagnostics(events, notice_error, notice_exception)
    current = None
    previous = None
    remaining = iter(actions)
    by_images, by_frame = {}, {}
    for item in actions:
        by_images.setdefault(tuple(item.pair[2]), item)
        by_frame.setdefault(item.pair[1][-1]['frame'], item)

    def camera_next():
        nonlocal current, previous
        if previous is not None:
            if not previous.completed.wait(3):
                raise AssertionError('Previous input did not complete')
        current = next(remaining, None)
        if current is None:
            stop.set()
            return None
        previous = current
        if current.error == 'no-pair':
            current.completed.set()
            return None
        if current.error == 'duplicate':
            current.completed.set()
        if camera:
            try:
                return camera_read(current)
            except p.Invalid:
                current.completed.set()
                raise
        return deepcopy(current.pair)

    def view(binding, frames):
        item = by_frame[frames[-1]['frame']]
        result = calibration_view(binding, frames)
        if item.error == 'missing-calibration':
            result['calibration']['available'] = False
            item.completed.set()
        if item.error == 'mismatched-calibration':
            result['binding']['componentEpoch'] = fixtures.uid(999)
            item.completed.set()
        return result

    def infer(images):
        item = by_images[tuple(images)]
        if path == 'main' and item.error == 'preparation':
            item.completed.set()
            raise p.Invalid('PREPARATION_FAILED')
        inferred.append(item.number)
        if item.error == 'inference':
            item.completed.set()
            raise p.Invalid('INFERENCE_FAILED')
        models, timings = model_output(item.number)
        if item.error == 'validation':
            models['autodrive']['distanceNormalized'] = -1.
            item.completed.set()
        return models, timings

    def prepare(images, mappings, slot):
        item = by_images[tuple(images)]
        prepared.append((item.number, slot))
        if item.error == 'preparation':
            item.completed.set()
            raise p.Invalid('PREPARATION_FAILED')
        return images

    def publish(value, epoch, request):
        item = by_frame[value['frames'][-1]['frame']]
        attempted.append((deepcopy(value), epoch))
        events.append(('attempt', item.number))
        try:
            if stop_in_publish and item is actions[-1]:
                stop.set()
            response = request(item)
            accepted.append((deepcopy(value), epoch))
            events.append(('accepted', item.number))
            return response
        finally:
            item.completed.set()

    class Publisher:
        epoch = None

        def __init__(self, role):
            assert role == 'perception-publish'

        def request(self, operation, *, binding=None, frames=None, value=None):
            if operation == 'status':
                self.epoch = fixtures.uid(100 + (0 if frames is None else by_frame[frames[-1]['frame']].number))
                return None if frames is None else view(binding, frames)
            def outcome(item):
                if isinstance(item.outcome, Exception):
                    raise item.outcome
                return dict(state='ACCEPTED')
            return publish(value, self.epoch, outcome)

    class RealPublisher(client.Client):
        def request(self, operation, **kwargs):
            if operation != 'publish':
                return super().request(operation, **kwargs)
            return publish(kwargs['value'], self.epoch,
                           lambda _: super(RealPublisher, self).request(operation, **kwargs))

    class Connection:
        def __init__(self):
            self.messages = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def settimeout(self, timeout):
            assert timeout == 2

        def connect(self, address):
            assert address.endswith('exchange.sock') or address.endswith('camera.sock')

    def send(connection, message, *_):
        connection.messages.append(deepcopy(message))

    def receive(connection, *_):
        request = connection.messages[0]
        if request['operation'] == 'pair':
            return camera_envelope(current)
        if request['operation'] == 'status':
            if len(connection.messages) == 2:
                return view(request['binding'], request['frames'])
            connection.messages.append(None)
            number = 0 if 'frames' not in request else by_frame[request['frames'][-1]['frame']].number
            return dict(schemaVersion=1, exchangeEpoch=fixtures.uid(100 + number),
                        state='STATUS' if 'frames' not in request else 'CALIBRATION', reason='CURRENT')
        item = by_frame[connection.messages[1]['frames'][-1]['frame']]
        if isinstance(item.outcome, Exception):
            raise item.outcome
        response = dict(schemaVersion=1, exchangeEpoch=request['exchangeEpoch'], state='ACCEPTED', reason='CURRENT')
        if item.outcome == 'rejected':
            response.update(state='REJECTED', reason='PUBLICATION_REJECTED')
        elif item.outcome == 'missing':
            return None
        elif item.outcome == 'invalid':
            response['state'] = 'STATUS'
        elif item.outcome == 'epoch':
            response['exchangeEpoch'] = fixtures.uid(999)
        elif item.outcome == 'schema':
            response['schemaVersion'] = 2
        return response

    camera_bodies = []

    def camera_envelope(item):
        binding, frames, images = item.pair
        rows = [dict(schemaVersion=1, profile='front-rgb-jpeg-720p-v1',
                     **{key: value for key, value in binding.items() if key != 'componentEpoch'},
                     **frame, clock='CARLA_WORLD_SNAPSHOT_FRAME_MATCH', encoding='JPEG',
                     width=1280, height=720, payloadBytes=len(raw)) for frame, raw in zip(frames, images)]
        camera_bodies[:] = images
        if item.error in ('source', 'session', 'camera', 'calibration'):
            key = dict(source='sourceId', session='sourceEpoch', camera='cameraId', calibration='calibrationId')[item.error]
            rows[1][key] = 'rear' if key == 'cameraId' else fixtures.uid(999)
        if item.error == 'digest':
            camera_bodies[1] = camera_bodies[1][:-3] + b'\x01\xff\xd9'
        return dict(schemaVersion=1, componentEpoch=binding['componentEpoch'], status='CURRENT', state='PAIR', frames=rows)

    def camera_read(item):
        return client.camera_pair()

    runtime = SimpleNamespace(run=lambda images, _: infer(images), prepare_pair=prepare,
                              infer_prepared=infer, close=lambda: events.append(('closed', None)))
    json_dumps = json.dumps

    def serialize(value, *args, **kwargs):
        if isinstance(value, dict) and value.get('reason') == 'PUBLICATION_RECOVERED':
            raise ValueError('Synthetic recovery serialization failure')
        return json_dumps(value, *args, **kwargs)

    with ExitStack() as stack:
        if serialization_error:
            stack.enter_context(patch.object(module.json, 'dumps', side_effect=serialize))
        stack.enter_context(patch.object(module, 'Client', RealPublisher if real_client else Publisher))
        stack.enter_context(patch.object(module, 'camera_pair', side_effect=camera_next))
        stack.enter_context(patch.object(module, 'uuid4', return_value=fixtures.uid(4)))
        if camera or real_client:
            stack.enter_context(patch.object(client.socket, 'socket', side_effect=lambda *_: Connection()))
            stack.enter_context(patch.object(client.ipc, 'send', side_effect=send))
            stack.enter_context(patch.object(client.ipc, 'receive', side_effect=receive))
            stack.enter_context(patch.object(client.ipc, 'exact', side_effect=lambda *_: camera_bodies.pop(0)))
        if path == 'main':
            stack.enter_context(patch.object(entry, 'threading', SimpleNamespace(Event=lambda: stop)))
            stack.enter_context(patch.object(entry, 'sys', SimpleNamespace(platform='linux',
                stdout=None if stdout_absent else diagnostics)))
            stack.enter_context(patch.object(entry, 'os', SimpleNamespace(uname=lambda: SimpleNamespace(machine='aarch64'), getuid=lambda: 1000)))
            # Replace only the manifest filesystem boundary, keeping version validation.
            root = stack.enter_context(patch.object(entry, 'Path'))
            root.return_value.__truediv__.return_value.read_bytes.return_value = b'{"version":"0.2.5"}'
            stack.enter_context(patch.object(entry, 'Runtime', return_value=runtime))
            signals = stack.enter_context(patch.object(entry.signal, 'signal'))
        stack.enter_context(redirect_stdout(None if stdout_absent else diagnostics))
        with ThreadPoolExecutor(max_workers=1) as driver:
            future = driver.submit(entry.main if path == 'main' else pipeline.run_pipeline,
                                   *(() if path == 'main' else (runtime, stop, '0.2.5')))
            try:
                future.result(timeout=5)
            finally:
                stop.set()
                for item in actions:
                    item.completed.set()
        if path == 'main':
            assert signals.call_count == 2
            assert events[-1] == ('closed', None)
    try:
        logs = [json.loads(line) for line in diagnostics.getvalue().splitlines()]
    except json.JSONDecodeError as error:
        raise AssertionError(f'Diagnostics merged JSON records: {error}') from error
    return SimpleNamespace(attempted=attempted, accepted=accepted, events=events,
                           inferred=inferred, prepared=prepared, waits=stop.waits,
                           notice_writes=diagnostics.notice_writes, notice_flushes=diagnostics.notice_flushes,
                           notice_chunks=diagnostics.notice_chunks, logs=logs)


def recovery(result):
    return [row for row in result.logs if row['reason'] == 'PUBLICATION_RECOVERED']


def assert_publication_order(testcase, result, attempted, accepted, recovered, *, originals=None):
    """Require exact captures and accepted-pair notice windows, including silence."""
    originals = originals or {number: pair(number) for number in attempted}
    for actual, expected in ((result.attempted, attempted), (result.accepted, accepted)):
        testcase.assertEqual([(value['binding'], value['frames']) for value, _ in actual],
                             [(originals[number][0], originals[number][1]) for number in expected])
    testcase.assertEqual([value for kind, value in result.events if kind == 'attempt'], attempted)
    testcase.assertEqual([value for kind, value in result.events if kind == 'accepted'], accepted)
    notices = [index for index, (kind, value) in enumerate(result.events)
               if kind == 'log' and value['reason'] == 'PUBLICATION_RECOVERED']
    testcase.assertEqual(len(recovery(result)), len(recovered))
    testcase.assertEqual(len(notices), len(recovered))
    for number, notice in zip(recovered, notices):
        testcase.assertIn(number, accepted)
        testcase.assertIn(('accepted', number), result.events)
        acceptance = result.events.index(('accepted', number))
        testcase.assertLess(acceptance, notice, f'Pair {number} must be accepted before its recovery notice')
        following = [index for index, (kind, _) in enumerate(result.events)
                     if kind == 'attempt' and index > acceptance]
        if following:
            testcase.assertLess(notice, following[0], f'Pair {number} recovery must precede the next attempt')


def pipeline_output_overlap(*, synchronize=True):
    """Force capture reporting between a recovery JSON write and its newline.

    Observe the real lock API so the locked case never waits for a write that
    cannot enter. Without locking, force both writes before recovery's newline.
    An absent recovery notice reaches a bounded assertion instead of hanging.
    """
    stop = Stop()
    recovery_started, failure_serialized = Event(), Event()
    capture_output_attempt, capture_written, capture_flushed = Event(), Event(), Event()
    locks, events = [], []
    capture_thread = None
    inputs = [pair(1), pair(2)]
    next_input = 0

    class ObservedLock:
        def __init__(self):
            self.lock = Lock()
            self.owner = None
            locks.append(self)

        def __enter__(self):
            if get_ident() == capture_thread and recovery_started.is_set():
                capture_output_attempt.set()
            if synchronize:
                assert self.lock.acquire(timeout=3), 'Output lock acquisition timed out'
                self.owner = get_ident()
            return self

        def __exit__(self, *_):
            if synchronize:
                self.owner = None
                self.lock.release()

    class OverlapOutput(StringIO):
        def write(self, text):
            # Simulate a sink yielding inside one complete write, before newline.
            suffix = '\n' if text.startswith('{') and text.endswith('\n') and json.loads(text)['reason'] == 'PUBLICATION_RECOVERED' else ''
            result = super().write(text[:-1] if suffix else text)
            if text.startswith('{'):
                row = json.loads(text)
                events.append(('log', row['reason']))
                if row['reason'] == 'PUBLICATION_RECOVERED':
                    recovery_started.set()
                    assert failure_serialized.wait(3), 'Capture failure did not reach serialization'
                    if locks and locks[0].owner == get_ident():
                        assert capture_output_attempt.wait(3), 'Capture reporter did not attempt the shared lock'
                        assert not capture_written.is_set(), 'Capture record entered during recovery output'
                    else:
                        assert capture_written.wait(3), 'Unlocked capture record did not enter'
                        assert capture_flushed.wait(3), 'Unlocked capture record did not finish'
                elif row['reason'] == 'CAPTURE_OVERLAP':
                    capture_written.set()
            if suffix:
                super().write(suffix)
            return result + len(suffix)

        def flush(self):
            if get_ident() == capture_thread and capture_written.is_set():
                capture_flushed.set()
            return super().flush()

    json_dumps = json.dumps

    def serialize(value, *args, **kwargs):
        result = json_dumps(value, *args, **kwargs)
        if isinstance(value, dict) and value.get('reason') == 'CAPTURE_OVERLAP':
            failure_serialized.set()
        return result

    def camera_next():
        nonlocal next_input, capture_thread
        capture_thread = get_ident()
        next_input += 1
        if next_input <= 2:
            return deepcopy(inputs[next_input - 1])
        if next_input == 3:
            assert recovery_started.wait(3), 'Expected recovery notice was not attempted'
            raise p.Invalid('CAPTURE_OVERLAP')
        stop.set()
        return None

    class Publisher:
        epoch = None

        def __init__(self, role):
            assert role == 'perception-publish'

        def request(self, operation, *, binding=None, frames=None, value=None):
            if operation == 'status':
                if frames is None:
                    return None
                self.epoch = fixtures.uid(100 + frames[-1]['frame'])
                return calibration_view(binding, frames)
            number = value['producer']['sequence']
            events.append(('attempt', number))
            if number == 1:
                raise p.Invalid('OUTAGE')
            events.append(('accepted', number))
            return dict(state='ACCEPTED')

    output = OverlapOutput()
    runtime = SimpleNamespace(prepare_pair=lambda images, *_: images,
                              infer_prepared=lambda _: model_output(1))
    with (patch.object(pipeline, 'Client', Publisher),
          patch.object(pipeline, 'camera_pair', side_effect=camera_next),
          patch.object(pipeline, 'Lock', side_effect=ObservedLock, create=True),
          patch.object(pipeline.json, 'dumps', side_effect=serialize),
          redirect_stdout(output), ThreadPoolExecutor(max_workers=1) as driver):
        future = driver.submit(pipeline.run_pipeline, runtime, stop, '0.2.5')
        try:
            future.result(timeout=8)
        finally:
            stop.set()
            # Always unblock injected boundaries, including negative controls.
            for event in (recovery_started, failure_serialized, capture_output_attempt, capture_written, capture_flushed):
                event.set()
    return output.getvalue(), events, locks


def assert_pipeline_output(testcase, raw, events, locks):
    try:
        records = [json.loads(line) for line in raw.splitlines()]
    except json.JSONDecodeError as error:
        testcase.fail(f'Overlapping diagnostics merged JSON records: {error}')
    testcase.assertEqual([row['reason'] for row in records],
                         ['OUTAGE', 'PUBLICATION_RECOVERED', 'CAPTURE_OVERLAP'])
    testcase.assertEqual(len([row for row in records if row['reason'] == 'PUBLICATION_RECOVERED']), 1)
    testcase.assertEqual(len(locks), 1)
    testcase.assertIsNone(locks[0].owner)
    testcase.assertFalse(locks[0].lock.locked())
    testcase.assertEqual([value for kind, value in events if kind == 'attempt'], [1, 2])
    testcase.assertEqual([value for kind, value in events if kind == 'accepted'], [2])
    testcase.assertIn(('accepted', 2), events)
    testcase.assertIn(('log', 'PUBLICATION_RECOVERED'), events)
    testcase.assertLess(events.index(('accepted', 2)), events.index(('log', 'PUBLICATION_RECOVERED')))


class PublicationRecoveryTests(unittest.TestCase):
    paths = ('main', 'pipeline')

    def test_normal_success_is_silent(self):
        for path in self.paths:
            with self.subTest(path=path):
                result = exercise(path, [action(1), action(2)])
                assert_publication_order(self, result, [1, 2], [1, 2], [])
                self.assertEqual(len(result.attempted), 2)
                self.assertEqual(len(result.accepted), 2)
                self.assertEqual(result.logs, [])

    def test_continuing_outage_coalesces_and_retains_failure_suppression(self):
        for path in self.paths:
            with self.subTest(path=path):
                result = exercise(path, [action(1, outcome=p.Invalid('OUTAGE')),
                    action(2, outcome=p.Invalid('OUTAGE')), action(3, outcome=OSError())])
                assert_publication_order(self, result, [1, 2, 3], [], [])
                self.assertEqual(len(result.attempted), 3)
                self.assertEqual(result.accepted, [])
                self.assertEqual([row['reason'] for row in result.logs], ['OUTAGE', 'RESOURCE_UNAVAILABLE'])
                self.assertEqual(result.waits.count(.1), 3)
                self.assertEqual(recovery(result), [])

    def test_first_recovery_follows_acceptance_then_success_is_silent(self):
        for path in self.paths:
            with self.subTest(path=path):
                result = exercise(path, [action(1, outcome=p.Invalid('OUTAGE')), action(2), action(3)])
                assert_publication_order(self, result, [1, 2, 3], [2, 3], [2])
                self.assertEqual(len(result.attempted), 3)
                self.assertEqual(len(result.accepted), 2)
                self.assertEqual(len(recovery(result)), 1)
                notices = [i for i, event in enumerate(result.events) if event[0] == 'log' and event[1]['reason'] == 'PUBLICATION_RECOVERED']
                self.assertLess(result.events.index(('accepted', 2)), notices[0])
                self.assertLess(notices[0], result.events.index(('attempt', 3)))
                self.assertIn('publication recovered', recovery(result)[0]['message'])
            for notice_exception in (OSError, ValueError):
                for notice_error in ('write', 'flush'):
                    with self.subTest(path=path, notice_error=notice_error, exception=notice_exception.__name__):
                        result = exercise(path, [action(1, outcome=p.Invalid('OUTAGE')), action(2),
                            action(3), action(4, outcome=p.Invalid('OUTAGE'))],
                            notice_error=notice_error, notice_exception=notice_exception)
                        assert_publication_order(self, result, [1, 2, 3, 4], [2, 3],
                                                 [2] if notice_error == 'flush' else [])
                        self.assertEqual(len(result.attempted), 4)
                        self.assertEqual([value['frames'] for value, _ in result.accepted], [pair(2)[1], pair(3)[1]])
                        self.assertEqual(result.notice_writes, 1)
                        self.assertEqual(result.notice_flushes, int(notice_error == 'flush'))
                        self.assertEqual(len(recovery(result)), int(notice_error == 'flush'))
                        self.assertEqual([row['reason'] for row in result.logs if row['state'] == 'UNAVAILABLE'],
                                         ['OUTAGE', 'OUTAGE'])
                        self.assertEqual(result.waits.count(.1), 2)
                        errors = [i for i, event in enumerate(result.events) if event == ('diagnostic_error', notice_error)]
                        self.assertEqual(len(errors), 1)
                        self.assertLess(result.events.index(('accepted', 2)), errors[0])
                        self.assertLess(errors[0], result.events.index(('attempt', 3)))
            with self.subTest(path=path, serialization='not-an-output-error'):
                with self.assertRaisesRegex(ValueError, 'Synthetic recovery serialization failure'):
                    exercise(path, [action(1, outcome=p.Invalid('OUTAGE')), action(2)], serialization_error=True)
            with self.subTest(path=path, output='single-write-with-newline'):
                result = exercise(path, [action(1, outcome=p.Invalid('OUTAGE')), action(2),
                    action(3), action(4, outcome=p.Invalid('OUTAGE'))], notice_error='newline')
                assert_publication_order(self, result, [1, 2, 3, 4], [2, 3], [2])
                self.assertEqual(len(result.attempted), 4)
                self.assertEqual([value['frames'] for value, _ in result.accepted], [pair(2)[1], pair(3)[1]])
                self.assertEqual(len(result.notice_chunks), 1)
                self.assertTrue(result.notice_chunks[0].endswith('\n'))
                self.assertEqual(result.notice_chunks[0].count('\n'), 1)
                self.assertEqual(len(recovery(result)), 1)
                self.assertEqual(json.loads(result.notice_chunks[0]), recovery(result)[0])
                self.assertEqual(result.notice_flushes, 1)
                self.assertEqual([row['reason'] for row in result.logs],
                                 ['OUTAGE', 'PUBLICATION_RECOVERED', 'OUTAGE'])
                self.assertFalse(any(kind == 'diagnostic_error' for kind, _ in result.events))
                self.assertEqual(result.waits.count(.1), 2)
            with self.subTest(path=path, output='absent-stdout'):
                result = exercise(path, [action(1, outcome=p.Invalid('OUTAGE')), action(2),
                    action(3), action(4, outcome=p.Invalid('OUTAGE'))], stdout_absent=True)
                assert_publication_order(self, result, [1, 2, 3, 4], [2, 3], [])
                self.assertEqual(len(result.attempted), 4)
                self.assertEqual([value['frames'] for value, _ in result.accepted], [pair(2)[1], pair(3)[1]])
                self.assertEqual(result.notice_writes, 0)
                self.assertEqual(result.logs, [])
                self.assertEqual(result.waits.count(.1), 2)
        with self.subTest(path='pipeline', output='capture-failure-overlaps-recovery'):
            assert_pipeline_output(self, *pipeline_output_overlap())
        with self.subTest(path='pipeline', output='unlocked-negative-control'):
            observation = pipeline_output_overlap(synchronize=False)
            with self.assertRaisesRegex(AssertionError, 'Overlapping diagnostics merged JSON records'):
                assert_pipeline_output(self, *observation)

    def test_two_episodes_use_eight_distinct_original_payloads_without_replay(self):
        for path in self.paths:
            with self.subTest(path=path):
                inputs = [action(number, outcome=p.Invalid('OUTAGE') if number in (3, 4, 7) else None)
                          for number in range(1, 9)]
                result = exercise(path, inputs)
                assert_publication_order(self, result, list(range(1, 9)), [1, 2, 5, 6, 8], [5, 8])
                self.assertEqual(result.inferred, list(range(1, 9)))
                self.assertEqual([value['frames'] for value, _ in result.attempted], [item.pair[1] for item in inputs])
                self.assertEqual([value['frames'] for value, _ in result.accepted], [inputs[n - 1].pair[1] for n in (1, 2, 5, 6, 8)])
                counts = {number: 0 for number in range(1, 9)}
                latest_acceptance = None
                for kind, value in result.events:
                    if kind == 'accepted':
                        latest_acceptance = value
                    if kind == 'log' and value['reason'] == 'PUBLICATION_RECOVERED':
                        self.assertIn(latest_acceptance, counts)
                        counts[latest_acceptance] += 1
                self.assertEqual(list(counts.values()), [0, 0, 0, 0, 1, 0, 0, 1])
                for sequence, ((value, exchange_epoch), item) in enumerate(zip(result.attempted, inputs), 1):
                    expected = fixtures.perception(sequence, current=2 * item.number)
                    expected.update(binding=item.pair[0], frames=item.pair[1], models=model_output(item.number)[0],
                                    timingsMs=model_output(item.number)[1])
                    expected['producer']['serviceVersion'] = '0.2.5'
                    self.assertEqual(value, expected)
                    self.assertEqual(exchange_epoch, fixtures.uid(100 + item.number))
                    p.perception(value)
                self.assertEqual(result.accepted, [result.attempted[n - 1] for n in (1, 2, 5, 6, 8)])

    def test_pre_call_errors_preserve_clean_and_pending_lifetimes(self):
        errors = ('no-pair', 'duplicate', 'missing-calibration', 'mismatched-calibration', 'inference', 'validation')
        for path in self.paths:
            for pending in (False, True):
                for error in errors + ('preparation',):
                    with self.subTest(path=path, pending=pending, error=error):
                        first = action(1, outcome=p.Invalid('OUTAGE') if pending else None)
                        rejected = action(2, error=error)
                        if error == 'duplicate':
                            rejected.pair = deepcopy(first.pair)
                        result = exercise(path, [first, rejected, action(3)])
                        assert_publication_order(self, result, [1, 3], [3] if pending else [1, 3],
                                                 [3] if pending else [])
                        self.assertEqual(len(result.attempted), 2)
                        self.assertEqual(len(result.accepted), 1 if pending else 2)
                        self.assertEqual(len(recovery(result)), int(pending))
                        self.assertEqual(result.inferred, [1, 2, 3] if error in ('inference', 'validation') else [1, 3])
                        self.assertEqual(result.attempted[-1][0]['frames'], pair(3)[1])
                        self.assertEqual(result.attempted[-1][0]['producer']['sequence'], 3 if error == 'validation' else 2)
                with self.subTest(path=path, pending=pending, interleaved=True):
                    first = action(1, outcome=p.Invalid('OUTAGE') if pending else None)
                    duplicate = action(2, error='duplicate')
                    duplicate.pair = deepcopy(first.pair)
                    result = exercise(path, [first, duplicate, action(3, error='missing-calibration'),
                        action(4, error='mismatched-calibration'), action(5, error='inference'), action(6)])
                    assert_publication_order(self, result, [1, 6], [6] if pending else [1, 6],
                                             [6] if pending else [])
                    self.assertEqual(result.inferred, [1, 5, 6])
                    self.assertEqual(len(result.attempted), 2)
                    self.assertEqual(len(result.accepted), 1 if pending else 2)
                    self.assertEqual(len(recovery(result)), int(pending))

    def test_fresh_results_keep_closed_schema_and_all_model_content(self):
        for path in self.paths:
            with self.subTest(path=path):
                result = exercise(path, [action(1, outcome=OSError()), action(2)])
                assert_publication_order(self, result, [1, 2], [2], [2])
                failed, fresh = [value for value, _ in result.attempted]
                self.assertNotEqual(failed['frames'], fresh['frames'])
                self.assertNotEqual(failed['models'], fresh['models'])
                self.assertEqual(result.accepted[0][0], fresh)
                self.assertEqual(fresh['models'], model_output(2)[0])
                self.assertEqual(fresh['modelProfile'], p.MODEL_PROFILE)
                self.assertEqual(fresh['preprocessingProfile'], p.PREPROCESSING_PROFILE)
                with self.assertRaises(p.Invalid):
                    p.perception(dict(fresh, recovery=True))
                self.assertEqual(len(recovery(result)), 1)
                self.assertEqual(set(recovery(result)[0]), {'state', 'reason', 'message'})
        # Retain actual preprocessing and model-input routing with injected sessions.
        # No model files or runtime constructor are used on the development host.
        with self.subTest(routing='newer-single-image-and-ordered-temporal-mappings'):
            runtime = Runtime.__new__(Runtime)
            runtime.np = np
            old = np.full((720, 1280, 3), 19, dtype=np.uint8)
            new = np.full_like(old, 183)
            cropped = np.full((512, 1024, 3), 183, dtype=np.uint8)
            warped = [np.full_like(cropped, value) for value in (23, 191)]
            mappings = [[[1., 0., offset], [0., 1., 0.], [0., 0., 1.]] for offset in (2., 7.)]
            runtime.cv2 = SimpleNamespace(imdecode=Mock(side_effect=[old, new]), IMREAD_COLOR=1,
                resize=Mock(return_value=cropped), warpPerspective=Mock(side_effect=warped),
                INTER_LINEAR=1, BORDER_REFLECT_101=4)
            runtime.ort = SimpleNamespace(RunOptions=lambda: SimpleNamespace(add_run_config_entry=lambda *_: None))
            speed = np.zeros((1, 8, 10752), dtype=np.float32)
            speed[:, 4:] = -1000
            runtime.sessions = {
                'autodrive': Mock(run=Mock(return_value=[np.array([[value]]) for value in (.5, 0., 0.)])),
                'autosteer': Mock(run=Mock(return_value=[np.full((1, 1, 64, 1), value) for value in (.5, 1.)])),
                'autospeed': Mock(run=Mock(return_value=[speed]))}
            runtime.names = dict(autodrive=['older', 'newer'], autosteer=['image'], autospeed=['image'])
            with ThreadPoolExecutor(max_workers=3) as runtime.pool:
                runtime.run(pair(1)[2], mappings)
            self.assertTrue(np.all(runtime.cv2.resize.call_args.args[0] == 183))
            for call, image, mapping in zip(runtime.cv2.warpPerspective.call_args_list, (old, new), mappings):
                self.assertIs(call.args[0], image)
                np.testing.assert_array_equal(call.args[1], mapping)
            for name in ('autospeed', 'autosteer'):
                np.testing.assert_array_equal(runtime.sessions[name].run.call_args.args[1]['image'], chw(cropped, np))
            feed = runtime.sessions['autodrive'].run.call_args.args[1]
            for key, image in zip(('older', 'newer'), warped):
                np.testing.assert_array_equal(feed[key], chw(image, np, True))

    def test_invalid_acceptance_does_not_consume_pending(self):
        for path in self.paths:
            with self.subTest(path=path):
                outcomes = ('rejected', 'missing', 'invalid', 'epoch', 'schema', OSError(), None)
                result = exercise(path, [action(n, outcome=outcome) for n, outcome in enumerate(outcomes, 1)], real_client=True)
                assert_publication_order(self, result, list(range(1, 8)), [7], [7])
                self.assertEqual(len(result.attempted), 7)
                self.assertEqual(len(result.accepted), 1)
                self.assertEqual(result.accepted[0][0]['frames'], pair(7)[1])
                self.assertEqual(len(recovery(result)), 1)
                self.assertEqual(result.events[-2 if path == 'main' else -1][0], 'log')

    def test_stop_drains_accepted_work_and_new_lifetime_starts_clean(self):
        for path in self.paths:
            with self.subTest(path=path):
                pending = exercise(path, [action(1, outcome=OSError())], stop_in_publish=True)
                assert_publication_order(self, pending, [1], [], [])
                self.assertEqual(recovery(pending), [])
                clean = exercise(path, [action(3)])
                assert_publication_order(self, clean, [3], [3], [])
                self.assertEqual(recovery(clean), [])
                drained = exercise(path, [action(1, outcome=OSError()), action(2)], stop_in_publish=True)
                assert_publication_order(self, drained, [1, 2], [2], [2])
                self.assertEqual(len(drained.accepted), 1)
                self.assertEqual(len(recovery(drained)), 1)

    def test_camera_admission_matrix_into_each_loop(self):
        cases = ('79', '80', '120', '121', 'frame', 'reversed-frame', 'simulation', 'sensor', 'reversed-sensor',
                 'source', 'session', 'camera', 'calibration', 'digest')
        for path in self.paths:
            for pending in (False, True):
                for case in cases:
                    with self.subTest(path=path, pending=pending, case=case):
                        first = action(1, outcome=OSError() if pending else None)
                        candidate = action(2, error=case)
                        old, new = candidate.pair[1]
                        if case.isdigit():
                            new['simulationTimeNs'] = old['simulationTimeNs'] + int(case) * 1000000
                            new['sensorSimulationTimeNs'] = new['simulationTimeNs']
                        elif case == 'frame':
                            new['frame'] = old['frame']
                        elif case == 'reversed-frame':
                            old['frame'], new['frame'] = new['frame'], old['frame']
                        elif case == 'simulation':
                            new['simulationTimeNs'] = old['simulationTimeNs']
                            new['sensorSimulationTimeNs'] = old['sensorSimulationTimeNs']
                        elif case == 'sensor':
                            old['sensorSimulationTimeNs'] = old['simulationTimeNs'] + 50000000
                            new['sensorSimulationTimeNs'] = new['simulationTimeNs'] - 50000000
                            self.assertEqual(old['sensorSimulationTimeNs'], new['sensorSimulationTimeNs'])
                        elif case == 'reversed-sensor':
                            old['sensorSimulationTimeNs'] = old['simulationTimeNs'] + 60000000
                            new['sensorSimulationTimeNs'] = new['simulationTimeNs'] - 60000000
                            self.assertGreater(old['sensorSimulationTimeNs'], new['sensorSimulationTimeNs'])
                            for frame in (old, new):
                                self.assertLess(abs(frame['sensorSimulationTimeNs'] - frame['simulationTimeNs']), 75000000)
                        result = exercise(path, [first, candidate, action(3)], camera=True)
                        valid = case in ('80', '120')
                        attempted = [1, 2, 3] if valid else [1, 3]
                        assert_publication_order(self, result, attempted, attempted[int(pending):],
                            [2 if valid else 3] if pending else [],
                            originals={1: first.pair, 2: candidate.pair, 3: pair(3)})
                        self.assertEqual(result.inferred, [1, 2, 3] if valid else [1, 3])
                        self.assertEqual(len(result.attempted), 3 if valid else 2)
                        self.assertEqual(len(result.accepted), (3 if valid else 2) - int(pending))
                        self.assertEqual(len(recovery(result)), int(pending))
                        if pending:
                            notices = [i for i, event in enumerate(result.events)
                                       if event[0] == 'log' and event[1]['reason'] == 'PUBLICATION_RECOVERED']
                            self.assertEqual(len(notices), 1)
                            self.assertEqual(result.events[notices[0] - 1], ('accepted', 2 if valid else 3))
                        if valid:
                            self.assertEqual(result.attempted[1][0]['frames'], candidate.pair[1])

    def test_real_client_acceptance_boundary_for_clean_and_pending(self):
        for path in self.paths:
            for pending in (False, True):
                for outcome in ('rejected', 'missing', 'invalid', 'epoch', 'schema', OSError(), None):
                    with self.subTest(path=path, pending=pending, outcome=outcome):
                        result = exercise(path, [action(1, outcome='rejected' if pending else None),
                                               action(2, outcome=outcome), action(3)], real_client=True)
                        failed = outcome is not None
                        accepted = ([] if pending else [1]) + ([] if failed else [2]) + [3]
                        assert_publication_order(self, result, [1, 2, 3], accepted,
                            [3] if failed else ([2] if pending else []))
                        self.assertEqual(len(result.attempted), 3)
                        self.assertEqual(len(result.accepted), 3 - int(pending) - int(failed))
                        self.assertEqual(len(recovery(result)), int(pending or failed))
                        for index, (kind, value) in enumerate(result.events):
                            if kind == 'log' and value['reason'] == 'PUBLICATION_RECOVERED':
                                self.assertEqual(result.events[index - 1][0], 'accepted')


if __name__ == '__main__':
    unittest.main()
