"""Pure contract tests, no production keys, media, GPU or network."""
import base64
import copy
import hashlib
import hmac
import json
from pathlib import Path
import unittest

from pmoves_common.sonic_geometry import prepare_sonic_render, SonicGeometryError

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sonic-projection.json"
TEST_KEY = b"synthetic-test-key-not-for-production"


def mac(packet):
    unsigned = {key: value for key, value in packet.items() if key != "sig"}
    data = json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return base64.b64encode(hmac.new(TEST_KEY, data, hashlib.sha256).digest()).decode()


def sign(envelope):
    packet = envelope["data"]
    packet["meta"]["signed"] = True
    packet["sig"] = {"alg": "HMAC-SHA256", "kid": "fixture", "hmac": mac(packet)}
    return envelope


def point(envelope):
    return envelope["data"]["super_nodes"][0]["constellations"][0]["points"][0]


def gate(envelope, locator, context_id, derivative_modality):
    packet = envelope["data"]
    return (hmac.compare_digest(packet["sig"]["hmac"], mac(packet))
            and locator == {"super_node_id": "sn-test", "constellation_id": "const-test",
                            "point_id": "track-test"}
            and context_id == "conch-test" and derivative_modality == "video")


class SonicGeometryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(FIXTURE.read_text(encoding="utf8"))
        self.envelope = sign(copy.deepcopy(self.fixture["envelope"]))

    def render(self, envelope=None, **overrides):
        arguments = dict(locator=self.fixture["locator"], context_id="conch-test",
                         derivative_modality="video", verify_and_authorize=gate)
        arguments.update(overrides)
        return prepare_sonic_render(self.envelope if envelope is None else envelope, **arguments)

    def test_shared_projection_and_narrow_derivative_provenance(self):
        source = point(self.envelope)
        source["meta"].update(path="/private/input.wav", clap_embedding=[1, 2])
        sign(self.envelope)
        original = copy.deepcopy(self.envelope)
        result = self.render()
        self.assertEqual(self.envelope, original)
        self.assertEqual(result["source_provenance"]["modality"], "audio")
        self.assertEqual(result["derivative_modality"], "video")
        self.assertEqual(result["source_provenance"]["point_id"], "track-test")
        expected = self.fixture["catalog"][0]["sonic_features"]
        self.assertEqual(result["source_provenance"]["sonic_features_hash"], expected["sonic_features_hash"])
        self.assertEqual(result["sonic_features"], {k: v for k, v in expected.items()
                                                  if not k.startswith("sonic_features_")})
        rendered = json.dumps(result)
        for private in ("private/input.wav", "clap_embedding", "HMAC-SHA256", "hmac"):
            self.assertNotIn(private, rendered)

    def test_unsigned_catalog_and_tampering_rejected(self):
        for bad in (self.fixture["envelope"], self.fixture["catalog"], self.envelope["data"]):
            with self.assertRaises(SonicGeometryError):
                self.render(bad)
        point(self.envelope)["meta"]["tempo_bpm"] = 123.0
        with self.assertRaises(SonicGeometryError):
            self.render()
        sign(self.envelope)  # Still inconsistent projection digest.
        with self.assertRaises(SonicGeometryError):
            self.render()

    def test_request_gate_denials_and_truthy_nonbool(self):
        for kwargs in ({"context_id": "other"}, {"derivative_modality": "image"},
                       {"verify_and_authorize": lambda *_: 1},
                       {"verify_and_authorize": lambda *_: {"valid": True}},
                       {"verify_and_authorize": lambda *_: False}):
            with self.subTest(kwargs=kwargs), self.assertRaises(SonicGeometryError):
                self.render(**kwargs)

    def test_mutating_verifier_denied(self):
        def mutate(envelope, *_):
            envelope["data"]["meta"]["source"] = "changed"
            return True
        with self.assertRaises(SonicGeometryError):
            self.render(verify_and_authorize=mutate)

    def test_duplicate_locator_and_non_audio_rejected(self):
        points = self.envelope["data"]["super_nodes"][0]["constellations"][0]["points"]
        points.append(copy.deepcopy(points[0]))
        sign(self.envelope)
        with self.assertRaises(SonicGeometryError):
            self.render()
        points.pop()
        points[0]["modality"] = "text"
        sign(self.envelope)
        with self.assertRaises(SonicGeometryError):
            self.render()

    def test_invalid_features_even_if_signed_and_hash_matches(self):
        cases = [{"tempo_bpm": True}, {"sonic_features_version": True},
                 {"beat_times": [2.0, 1.0]}, {"cymatic": {"n_fold": 9}},
                 {"cymatic": {"n_fold": 4, "path": "private.wav"}}]
        for changes in cases:
            envelope = copy.deepcopy(self.envelope)
            meta = point(envelope)["meta"]
            meta.update(changes)
            projection = {k: v for k, v in meta.items()
                          if k not in ("duration_s", "sonic_features_version", "sonic_features_hash")}
            meta["sonic_features_hash"] = hashlib.sha256(
                json.dumps(projection, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            sign(envelope)
            with self.subTest(changes=changes), self.assertRaises(SonicGeometryError):
                self.render(envelope)


if __name__ == "__main__":
    unittest.main()
