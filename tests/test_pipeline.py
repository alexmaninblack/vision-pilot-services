# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import fixtures
from vision_common import protocol as p
from vision_perception import pipeline


class PipelineTests(unittest.TestCase):
    def test_prepares_one_pair_ahead_and_publishes_with_pair_epoch(self):
        stop = Event()
        release_first = Event()
        first_inference = Event()
        second_preparation = Event()
        third_preparation = Event()
        prepared = []
        published = []
        captures = iter((fixtures.binding(), [fixtures.frame(frame - 1), fixtures.frame(frame)], [frame])
                        for frame in (2, 3, 4))

        class Capture:
            epoch = None

            def request(self, operation, *, binding=None, frames=None):
                if frames is None:
                    return None
                assert operation == 'status'
                self.epoch = fixtures.uid(frames[-1]['frame'] + 10)
                return dict(schemaVersion=1, kind='calibration', binding=binding, frames=frames,
                            calibration=dict(available=True, reason='CURRENT', profile=fixtures.profile(),
                                             rawToModel=[[[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]] * 2,
                                             resizedToVehicle=[fixtures.context()['calibration']['resizedToVehicle']] * 2))

        class Publisher:
            epoch = None

            def request(self, operation, *, value):
                assert operation == 'publish'
                published.append((value['producer']['sequence'], self.epoch))
                if value['producer']['sequence'] == 1:
                    raise p.Invalid('EXCHANGE_EPOCH_MISMATCH')
                if value['producer']['sequence'] == 3:
                    stop.set()

        def prepare(jpegs, mappings, slot):
            frame, = jpegs
            prepared.append(slot)
            if frame == 3:
                second_preparation.set()
            if frame == 4:
                third_preparation.set()
            return frame

        def infer(frame):
            if frame == 2:
                first_inference.set()
                assert release_first.wait(3)
            return fixtures.perception()['models'], dict(total=1.)

        runtime = SimpleNamespace(prepare_pair=prepare, infer_prepared=infer)
        diagnostics = StringIO()
        with (patch.object(pipeline, 'Client', side_effect=[Capture(), Publisher()]),
              patch.object(pipeline, 'camera_pair', side_effect=lambda: next(captures, None)),
              redirect_stdout(diagnostics), ThreadPoolExecutor(max_workers=1) as driver):
            work = driver.submit(pipeline.run_pipeline, runtime, stop, '0.2.5')
            try:
                self.assertTrue(first_inference.wait(2))
                self.assertTrue(second_preparation.wait(2))
                self.assertFalse(third_preparation.is_set())
            finally:
                release_first.set()
                # A failed assertion must release both driver and worker.
                if not second_preparation.is_set():
                    stop.set()
            try:
                work.result(timeout=3)
            finally:
                stop.set()

        self.assertEqual(prepared, [0, 1, 0])
        self.assertEqual(published, [(sequence, fixtures.uid(sequence + 11)) for sequence in (1, 2, 3)])
        self.assertIn('EXCHANGE_EPOCH_MISMATCH', diagnostics.getvalue())
        notices = [json.loads(line) for line in diagnostics.getvalue().splitlines()]
        self.assertEqual([row['reason'] for row in notices],
                         ['EXCHANGE_EPOCH_MISMATCH', 'PUBLICATION_RECOVERED'])
        self.assertEqual(notices[-1]['state'], 'AVAILABLE')


if __name__ == '__main__':
    unittest.main()
