# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Prepare one camera pair ahead of a single inference and publication worker."""
from concurrent.futures import ThreadPoolExecutor
import json
from uuid import uuid4

from vision_common import protocol as p
from vision_common.client import Client, camera_pair
from .runtime import calibration


def run_pipeline(runtime, stop, version):
    """Run with two input slots until stopped, then drain the in-flight pair."""
    capture = Client('perception-publish')
    publisher = Client('perception-publish')
    epoch = str(uuid4())
    sequence = 0
    last = None
    capture_failure = None
    publication_failure = None

    def report_failure(error, previous):
        code = str(error) if isinstance(error, p.Invalid) else 'RESOURCE_UNAVAILABLE'
        if code != previous:
            print(json.dumps(dict(state='UNAVAILABLE', reason=code)), flush=True)
        stop.wait(.1)
        return code

    def infer_and_publish(prepared, binding, frames, exchange_epoch):
        nonlocal sequence, publication_failure
        try:
            models, timings = runtime.infer_prepared(prepared)
            sequence += 1
            result = dict(schemaVersion=1, kind='perception', binding=binding, frames=frames,
                          producer=dict(epoch=epoch, sequence=sequence, serviceVersion=version),
                          modelProfile=p.MODEL_PROFILE, preprocessingProfile=p.PREPROCESSING_PROFILE,
                          models=models, timingsMs=timings)
            p.perception(result)
            # Preserve the Exchange epoch that granted this pair's calibration.
            publisher.epoch = exchange_epoch
            publisher.request('publish', value=result)
            publication_failure = None
        except (p.Invalid, OSError) as error:
            publication_failure = report_failure(error, publication_failure)

    with ThreadPoolExecutor(max_workers=1) as inference:
        pending = None
        slot = 0
        while not stop.is_set():
            if pending is not None and pending.done():
                pending.result()
                pending = None
            try:
                capture.request('status')
                pair = camera_pair()
                if pair is None:
                    stop.wait(.02)
                    continue
                binding, frames, jpegs = pair
                key = binding['componentEpoch'], binding['sourceEpoch'], frames[-1]['frame']
                p.require(key != last, 'CAMERA_PAIR_REPEATED')
                last = key
                view = capture.request('status', binding=binding, frames=frames)
                p.calibration(view)
                p.require(view['binding'] == binding and view['frames'] == frames, 'CALIBRATION_CAPTURE_MISMATCH')
                p.require(view['calibration']['available'], 'CALIBRATION_UNAVAILABLE')
                calibration(view['calibration']['profile'], binding['calibrationId'])
                prepared = runtime.prepare_pair(jpegs, view['calibration']['rawToModel'], slot)
                capture_failure = None
            except (p.Invalid, OSError) as error:
                capture_failure = report_failure(error, capture_failure)
                continue
            # The other slot can be written during inference. Before submitting
            # this slot, the previous worker must finish reading and publishing.
            if pending is not None:
                pending.result()
            if stop.is_set():
                break
            pending = inference.submit(infer_and_publish, prepared, binding, frames, capture.epoch)
            slot ^= 1
        if pending is not None:
            pending.result()
