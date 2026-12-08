"""Regression: decoder timestamps may restart during a long standby session."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('speech_kws', Path(__file__).parents[1] / 'kws.py')
kws = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kws)


class Stream:
    def __init__(self):
        self.ready = False

    def accept_waveform(self, rate, samples):
        self.ready = True


class Model:
    def __init__(self, verify=True):
        self.keyword_spotter = self
        self.streams = []
        self.verify = verify

    def create_stream(self):
        stream = Stream()
        self.streams.append(stream)
        return stream

    def is_ready(self, stream):
        return stream.ready

    def decode_stream(self, stream):
        stream.ready = False

    def get_result(self, stream):
        # Long-lived decoder reports stale local timestamps. Verification is
        # independently decoded relative to the retained two-second window.
        verified = stream is not self.streams[0]
        return SimpleNamespace(keyword='Friday' if not verified or self.verify else '',
                               timestamps=[1.4] if verified else [.2])


def test_long_standby_returns_absolute_sample_clock():
    with patch.object(kws, 'spotter', return_value=Model()):
        stream = kws.KeywordStream()
        stream.samples = 16000 * 60
        stream.recent = bytearray(b'\0\0' * 32000)
        result = stream.push(b'\0\0' * 1600)
        assert result['end_sample'] == round((60.1 - 2 + 1.4 + .08) * 16000)
        assert len(stream.recent) == 64000


def test_unverified_old_trigger_is_not_forwarded():
    with patch.object(kws, 'spotter', return_value=Model(verify=False)):
        stream = kws.KeywordStream()
        stream.samples = 16000 * 60
        assert stream.push(b'\0\0' * 1600) == {'detected': False}


def test_new_session_alignment_starts_at_zero():
    with patch.object(kws, 'spotter', return_value=Model()):
        stream = kws.KeywordStream()
        result = stream.push(b'\0\0' * 24000)
        assert result['end_sample'] == round(1.48 * 16000)
