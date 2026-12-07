# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
from hashlib import sha256
import unittest
from unittest.mock import Mock
from vision_assessment.core import Assessment
from vision_common.protocol import Invalid
import fixtures as f


def estimate():
    return dict(lead=dict(valid=True,present=False,distanceMetres=None,relativeSpeedMps=None,distanceStddevMetres=None),
        path=dict(valid=True,points=[[1.,0.],[2.,0.]],crossTrackMetres=0.,yawRadians=0.,curvaturePerMetre=0.),
        plan=dict(valid=True,accelerationMps2=0.,steeringRadians=[0.]*20))


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        self.algorithm=Mock();self.algorithm.update.return_value=estimate()
        self.core=Assessment(self.algorithm,epoch=f.uid(5),clock=lambda:1.)

    def test_first_warms_then_actual_elapsed_time_is_given_to_upstream(self):
        first=self.core.process(f.perception(),f.context());self.assertEqual(first['state'],'WARMING');self.algorithm.update.assert_not_called()
        second=self.core.process(f.perception(2,5),f.context(5));self.assertEqual(second['state'],'AVAILABLE')
        self.assertEqual(self.algorithm.update.call_args.args[-1],.3)
        self.assertFalse(second['lead']['present']);self.assertIsNone(second['lead']['distanceMetres'])

    def test_missing_speed_or_geometry_never_invents_a_plan(self):
        for field in ('dynamics','vehicleProfile'):
            core=Assessment(self.algorithm,epoch=f.uid(5),clock=lambda:1.);core.process(f.perception(),None)
            c=f.context(3);c[field]['available']=False
            for name in c[field]:
                if name!='available':c[field][name]=None
            value=core.process(f.perception(2,3),c)
            self.assertEqual(value['state'],'AVAILABLE');self.assertTrue(value['lead']['valid']);self.assertFalse(value['plan']['valid'])
        self.assertEqual(self.algorithm.update.call_count,2)

    def test_wrong_source_or_frame_does_not_reach_algorithm(self):
        self.core.process(f.perception(),None);context=f.context(3);context['binding']['sourceEpoch']=f.uid(88)
        with self.assertRaisesRegex(Invalid,'CONTEXT_CAPTURE_MISMATCH'):self.core.process(f.perception(2,3),context)
        self.algorithm.update.assert_not_called()

    def test_gap_and_producer_restart_reset_upstream_and_warm(self):
        self.core.process(f.perception(),None)
        value=self.core.process(f.perception(2,20),f.context(20));self.assertEqual(value['state'],'WARMING')
        next_raw=f.perception(1,21);next_raw['producer']['epoch']=f.uid(90)
        value=self.core.process(next_raw,f.context(21));self.assertEqual(value['state'],'WARMING')
        self.algorithm.update.assert_not_called();self.assertEqual(self.algorithm.reset.call_count,3)

    def test_context_recovery_does_not_resurrect_old_tracking(self):
        self.core.process(f.perception(),None)
        self.assertEqual(self.core.process(f.perception(2,3),None)['state'],'UNAVAILABLE')
        self.assertEqual(self.core.process(f.perception(3,4),f.context(4))['state'],'WARMING')
        self.algorithm.update.assert_not_called()
        self.assertEqual(self.core.process(f.perception(4,5),f.context(5))['state'],'AVAILABLE')

    def test_upstream_cut_is_not_a_second_copy_of_the_inference_executable(self):
        import json,hashlib
        root=Path(__file__).resolve().parents[1];lock=json.loads((root/'dependencies/upstream.json').read_bytes())
        self.assertEqual(lock['revision'],'e7e5c614832f175f1f9f10a0d0c0df2559ff2c38')
        for row in lock['importedFiles']:
            data=(root/row['path']).read_bytes();self.assertEqual(hashlib.sha256(data).hexdigest(),row['sha256'])
        headers=list((root/'third_party/vision_pilot/VisionPilot/modules/models/include/models').glob('*.hpp'))
        self.assertEqual(len(headers),3)
        for header in headers:
            text=header.read_text();self.assertNotIn('#include <engine/',text);self.assertNotIn('#include <onnxruntime_',text)
        planner=(root/'third_party/vision_pilot/VisionPilot/modules/safety_guardian/planning/src/planning.cpp').read_text()
        self.assertIn('ego_v * elapsed_seconds',planner);self.assertIn('v_plan + a_plan * dt',planner)


class AssessmentRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.algorithm = Mock()
        self.algorithm.update.return_value = estimate()
        self.core = Assessment(self.algorithm, epoch=f.uid(5), clock=lambda: 1.0)

    def assert_warming(self, raw, context, reason):
        resets = self.algorithm.reset.call_count
        updates = self.algorithm.update.call_count
        result = self.core.process(raw, context)
        self.assertEqual((result['state'], result['reason']), ('WARMING', reason))
        self.assertTrue(all(not result[name]['valid'] for name in ('path', 'lead', 'plan')))
        self.assertEqual(self.algorithm.reset.call_count, resets + 1)
        self.assertEqual(self.algorithm.update.call_count, updates)

    def assert_available(self, raw, context):
        resets = self.algorithm.reset.call_count
        result = self.core.process(raw, context)
        self.assertEqual(result['state'], 'AVAILABLE')
        self.assertEqual(result['frames'][-1], context['frame'])
        self.assertEqual(result['binding'], context['binding'])
        self.assertTrue(all(result[name]['valid'] for name in ('path', 'lead', 'plan')))
        self.assertEqual(self.algorithm.reset.call_count, resets)

    def test_startup_warms_then_resumes_on_a_fresh_match(self):
        self.assert_warming(f.perception(), f.context(), 'FIRST_INPUT')
        self.assert_available(f.perception(2, 3), f.context(3))

    def test_source_restart_warms_then_resumes_on_the_new_source(self):
        self.core.process(f.perception(), f.context())
        for sequence, number in ((2, 3), (3, 4)):
            raw, context = f.perception(sequence, number), f.context(number)
            raw['binding']['sourceEpoch'] = context['binding']['sourceEpoch'] = f.uid(90)
            if sequence == 2:
                self.assert_warming(raw, context, 'EPOCH_CHANGED')
            else:
                self.assert_available(raw, context)

    def test_producer_restart_warms_then_resumes_with_the_new_sequence(self):
        self.core.process(f.perception(), f.context())
        first, second = f.perception(1, 3), f.perception(2, 4)
        first['producer']['epoch'] = second['producer']['epoch'] = f.uid(90)
        self.assert_warming(first, f.context(3), 'EPOCH_CHANGED')
        self.assert_available(second, f.context(4))

    def test_calibration_change_warms_then_resumes_with_matching_calibration(self):
        self.core.process(f.perception(), f.context())
        # A distinct content digest for a supported calibration document.
        document = f.profile()['document'] + '\n'
        profile = {'id': sha256(document.encode()).hexdigest(), 'document': document}
        first, second = f.perception(2, 3), f.perception(3, 4)
        first_context, second_context = f.context(3), f.context(4)
        for raw, context in ((first, first_context), (second, second_context)):
            raw['binding']['calibrationId'] = context['binding']['calibrationId'] = profile['id']
            context['calibration']['profile'] = profile
        self.assert_warming(first, first_context, 'EPOCH_CHANGED')
        self.assert_available(second, second_context)

    def test_context_loss_suppresses_estimates_and_recovers_after_warmup(self):
        self.core.process(f.perception(), f.context())
        self.assert_available(f.perception(2, 3), f.context(3))
        resets = self.algorithm.reset.call_count
        updates = self.algorithm.update.call_count
        result = self.core.process(f.perception(3, 4), None)
        self.assertEqual((result['state'], result['reason']), ('UNAVAILABLE', 'CONTEXT_UNAVAILABLE'))
        self.assertTrue(all(not result[name]['valid'] for name in ('path', 'lead', 'plan')))
        self.assertEqual(self.algorithm.reset.call_count, resets + 1)
        self.assertEqual(self.algorithm.update.call_count, updates)
        self.assert_warming(f.perception(4, 5), f.context(5), 'INPUT_RECOVERED')
        self.assert_available(f.perception(5, 6), f.context(6))

    def test_gap_of_exactly_one_second_preserves_the_current_assessment(self):
        self.core.process(f.perception(), f.context())
        self.assert_available(f.perception(2, 12), f.context(12))
        self.assertEqual(self.algorithm.update.call_args.args[-1], 1.0)

    def test_gap_of_one_second_plus_one_nanosecond_resets_then_recovers(self):
        self.core.process(f.perception(), f.context())
        raw, context = f.perception(2, 12), f.context(12)
        for frame in [*raw['frames'], context['frame']]:
            frame['simulationTimeNs'] += 1
            frame['sensorSimulationTimeNs'] += 1
        context['dynamics']['simulationTimeNs'] += 1
        self.assert_warming(raw, context, 'CAPTURE_GAP')
        self.assert_available(f.perception(3, 13), f.context(13))


if __name__=='__main__':unittest.main()
