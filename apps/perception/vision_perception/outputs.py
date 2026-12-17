# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Bounded postprocessing derived from the pinned upstream model semantics."""
import math
from vision_common.protocol import number,require,vector


def sigmoid(value):
    number(value)
    if value>=0:return 1/(1+math.exp(-value))
    e=math.exp(value);return e/(1+e)


def autodrive(values):
    vector(values,3);distance,curve,logit=values;number(distance,0,1)
    return dict(valid=True,distanceNormalized=distance,curvatureRaw=curve,presenceProbability=sigmoid(logit))


def autosteer(positions,confidence):
    vector(positions,64);vector(confidence,64)
    return dict(valid=True,xp=list(positions),confidence=list(confidence))


def iou(a,b):
    intersection=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    area=lambda box:(box[2]-box[0])*(box[3]-box[1])
    return intersection/(area(a)+area(b)-intersection+1e-6)


def nms(candidates):
    # Upstream is class-agnostic, confidence .6, IoU .45. Stable input order is
    # retained for score ties; there are never unbounded returned detections.
    candidates=sorted(candidates,key=lambda row:row['score'],reverse=True);keep=[]
    for candidate in candidates:
        if all(iou(candidate['box'],row['box'])<=.45 for row in keep):keep.append(candidate)
        if len(keep)==128:break
    return keep


_AUTOSPEED_SCORE_MIN = .6


def _autospeed_detections(anchors):
    candidates = []
    for anchor in anchors:
        cx, cy, width, height = map(number, anchor[:4])
        scores = [sigmoid(logit) for logit in anchor[4:]]
        best = max(scores)
        if best < _AUTOSPEED_SCORE_MIN:
            continue
        require(width > 0 and height > 0, 'AUTOSPEED_BOX_INVALID')
        box = [cx-width/2, cy-height/2, cx+width/2, cy+height/2]
        require(box[0] < box[2] and box[1] < box[3], 'AUTOSPEED_BOX_INVALID')
        candidates.append(dict(
            box=box, score=best, classId=scores.index(best), probabilities=scores))
    return dict(valid=True, detections=nms(candidates))


def autospeed(channels):
    """Decode the existing eight lists of model channels."""
    require(type(channels) is list and len(channels)==8 and all(type(row) is list and len(row)==10752 for row in channels),'AUTOSPEED_SHAPE_INVALID')
    return _autospeed_detections(zip(*channels))


def autospeed_tensor(channels, np):
    """Decode the FP32 tensor by scanning confidence in NumPy."""
    require(isinstance(channels, np.ndarray) and channels.shape == (8, 10752)
            and channels.dtype == np.float32, 'AUTOSPEED_SHAPE_INVALID')
    require(bool(np.isfinite(channels).all()), 'NUMBER_INVALID')
    logit = math.log(_AUTOSPEED_SCORE_MIN / (1 - _AUTOSPEED_SCORE_MIN))
    # Keep the FP32 boundary candidate for the same scalar threshold check.
    lowest_logit = np.nextafter(np.float32(logit), np.float32(-np.inf))
    selected = channels[4:].max(axis=0) >= lowest_logit
    return _autospeed_detections(channels[:, selected].T.tolist())
