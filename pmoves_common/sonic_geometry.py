"""CHIT audio-to-Creator render-request metadata, without I/O or signing.

Call only from the trusted server/CONCH orchestration boundary, after applying
its request size limits. The verifier/authorizer is server-supplied, never a
field in a submitted workflow or a client-supplied flag.
"""
from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import hmac
import json
import math
import re

_FOLDS = {1, 2, 3, 4, 6, 12}
_KEYS = {"C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G",
         "G#", "Ab", "A", "A#", "Bb", "B"}
_NAMED = {7.83: "schumann", 40: "gamma", 136.1: "om", 432: "a432",
          **{f: f"solfeggio_{f}" for f in (174, 285, 396, 417, 528, 639, 741, 852, 963)}}
_LOCATOR = ("super_node_id", "constellation_id", "point_id")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")


class SonicGeometryError(ValueError):
    """Invalid or unauthorized source geometry."""


def _require(condition):
    if not condition:
        raise SonicGeometryError("Invalid or unauthorized sonic geometry")


def _number(value, high):
    return type(value) in (int, float) and 0 <= value <= high and math.isfinite(value)


def _id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _fields(source, limits):
    result = {}
    for key, high in limits.items():
        if key in source:
            _require(_number(source[key], high))
            result[key] = source[key]
    return result


def _tags(tags):
    _require(isinstance(tags, list) and len(tags) <= 6)
    seen = set()
    previous = None
    for tag in tags:
        _require(isinstance(tag, dict) and set(tag) == {"name", "target_hz", "peak_hz", "magnitude"})
        target, peak, magnitude = tag["target_hz"], tag["peak_hz"], tag["magnitude"]
        _require(_number(target, 20000) and target in _NAMED
                 and tag["name"] == _NAMED[target] and target not in seen)
        _require(_number(peak, 20000) and _number(magnitude, 1)
                 and target * 2 ** (-60 / 1200) <= peak <= target * 2 ** (60 / 1200))
        order = (-magnitude, target)
        _require(previous is None or previous <= order)
        previous = order
        seen.add(target)
    return copy.deepcopy(tags)


def _project(meta):
    _require(isinstance(meta, dict) and type(meta.get("sonic_features_version")) is int
             and meta["sonic_features_version"] == 1)
    digest = meta.get("sonic_features_hash")
    _require(isinstance(digest, str) and _HASH.fullmatch(digest) is not None)
    result = _fields(meta, {"tempo_bpm": 1000, "spectral_centroid": 384000,
                             "spectral_flatness": 1, "onset_rate": 10000, "key_strength": 1})
    for key, high in (("sample_rate", 768000), ("beat_count", 10000000)):
        if key in meta:
            value = meta[key]
            _require(type(value) is int and 0 <= value <= high
                     and (key != "sample_rate" or value > 0))
            result[key] = value
    if "key" in meta or "scale" in meta:
        _require(isinstance(meta.get("key"), str) and meta["key"] in _KEYS
                 and meta.get("scale") in ("major", "minor") and result.get("key_strength", 0) > 0)
        result.update(key=meta["key"], scale=meta["scale"])
    if "beat_times" in meta:
        beats = meta["beat_times"]
        # The point duration may be rounded for display. The producer's digest
        # binds the exact beat projection; apply its universal upper bound.
        _require(isinstance(beats, list) and len(beats) <= 64
                 and all(_number(t, 864000) for t in beats)
                 and all(a < b for a, b in zip(beats, beats[1:])))
        result["beat_times"] = list(beats)
    if "cymatic" in meta:
        cym = meta["cymatic"]
        _require(isinstance(cym, dict))
        measured = _fields(cym, {"harmonic_ratio": 1, "tonality": 1,
                                  "rotational_symmetry": 1, "symmetry": 1,
                                  "onset_rate": 10000, "spectral_centroid": 384000})
        if "n_fold" in cym:
            _require(type(cym["n_fold"]) is int and cym["n_fold"] in _FOLDS)
            measured["n_fold"] = cym["n_fold"]
        if "named_frequencies" in cym:
            measured["named_frequencies"] = _tags(cym["named_frequencies"])
        _require(bool(measured) and measured.keys() == cym.keys())
        result["cymatic"] = measured
    _require(bool(result))
    canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
    _require(hmac.compare_digest(hashlib.sha256(canonical.encode("utf-8")).hexdigest(), digest))
    return result, digest


def _one(items, identity, limit):
    _require(isinstance(items, list) and len(items) <= limit
             and all(isinstance(item, dict) for item in items))
    matches = [item for item in items if item.get("id") == identity]
    _require(len(matches) == 1)
    return matches[0]


def prepare_sonic_render(envelope, *, locator, context_id, derivative_modality,
                         verify_and_authorize):
    """Return narrow metadata for a CONCH-related Creator render request.

    `verify_and_authorize(original_envelope, locator, context_id,
    derivative_modality)` must verify the unchanged signed CGP with the
    existing CHIT gate (including the deployment's kid policy) and authorize
    the authenticated requester's selected audio point, context, and operation.
    Only literal True is accepted. It must be wired by trusted server code.
    Exceptions/denials stop the request; no render or event is submitted here.

    The output records source provenance, not a signature of a newly generated
    artifact. The normal completion callback owns the derivative's own CGP,
    signature and any separately authorized publication.
    """
    _require(isinstance(locator, dict) and set(locator) == set(_LOCATOR)
             and all(_id(locator[key]) for key in _LOCATOR) and _id(context_id))
    _require(derivative_modality in ("image", "video", "audio") and callable(verify_and_authorize))
    _require(isinstance(envelope, dict) and envelope.get("type") == "geometry.cgp.v1")
    packet = envelope.get("data")
    _require(isinstance(packet, dict) and packet.get("spec") == "chit.cgp.v0.2")
    sig, metadata = packet.get("sig"), packet.get("meta")
    _require(isinstance(metadata, dict) and metadata.get("signed") is True
             and isinstance(sig, dict) and sig.get("alg") == "HMAC-SHA256"
             and _id(sig.get("kid")) and isinstance(sig.get("hmac"), str))
    try:
        _require(len(sig["hmac"]) == 44 and len(base64.b64decode(sig["hmac"], validate=True)) == 32)
    except (binascii.Error, ValueError):
        raise SonicGeometryError("Invalid source signature") from None

    # Keep a snapshot so even a mutating authorizer cannot replace verified
    # metadata with a different projection. Use the same unchanged JSON data.
    snapshot = copy.deepcopy(envelope)
    requested = dict(locator)
    verified_input = copy.deepcopy(snapshot)
    _require(verify_and_authorize(verified_input, dict(requested),
                                  context_id, derivative_modality) is True)
    _require(verified_input == snapshot)
    packet = snapshot["data"]
    sn = _one(packet.get("super_nodes"), requested["super_node_id"], 64)
    constellation = _one(sn.get("constellations"), requested["constellation_id"], 256)
    point = _one(constellation.get("points"), requested["point_id"], 2048)
    _require(point.get("modality") == "audio")
    features, digest = _project(point.get("meta"))
    return {
        "source_provenance": {
            "spec": "chit.cgp.v0.2", "modality": "audio", **requested,
            "sonic_features_version": 1, "sonic_features_hash": digest,
        },
        "context_id": context_id,
        "derivative_modality": derivative_modality,
        "sonic_features": features,
    }
