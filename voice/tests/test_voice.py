import http.client
import io
import json
import os
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import av
import numpy as np
import pytest

import server
import transcribe

has_model = pytest.mark.skipif(
    not Path(transcribe.MODEL_DIR, "model.bin").exists(), reason="sem o modelo"
)


def sound(seconds: float, codec="libopus", container="webm", level=0.0) -> bytes:
    out, rate = io.BytesIO(), 48_000
    noise = np.random.default_rng(1).normal(0, level * 32767, int(rate * seconds))
    with av.open(out, "w", format=container) as target:
        stream = target.add_stream(codec, rate=rate, layout="mono")
        frame = av.AudioFrame.from_ndarray(noise.astype(np.int16)[None], "s16", "mono")
        frame.rate = rate
        codec_context = stream.codec_context
        size = codec_context.frame_size or 960
        resampler = av.AudioResampler(codec_context.format, "mono", rate, size)
        for piece in [*resampler.resample(frame), *resampler.resample(None), None]:
            for packet in stream.encode(piece):
                target.mux(packet)
    return out.getvalue()


@pytest.mark.parametrize(("codec", "container"), [("libopus", "webm"), ("libopus", "ogg")])
def test_reads_what_browsers_record(codec, container):
    audio = transcribe.decode(sound(2, codec, container, 0.1))
    assert audio.dtype == np.float32
    assert 1.8 < audio.size / transcribe.RATE < 2.2


def test_reads_what_safari_records():
    path = io.BytesIO()
    with av.open(path, "w", format="mp4") as target:
        stream = target.add_stream("aac", rate=48_000, layout="mono")
        for start in range(0, 96_000, 1024):
            frame = av.AudioFrame.from_ndarray(np.zeros((1, 1024), np.float32), "fltp", "mono")
            frame.rate, frame.pts = 48_000, start
            for packet in stream.encode(frame):
                target.mux(packet)
        for packet in stream.encode(None):
            target.mux(packet)
    assert 1.8 < transcribe.decode(path.getvalue()).size / transcribe.RATE < 2.2


def test_refuses_what_is_not_a_short_recording():
    with pytest.raises(transcribe.Unusable, match="não pôde ser lido"):
        transcribe.decode(b"isto nao e audio")
    with pytest.raises(transcribe.Unusable, match="dois minutos"):
        transcribe.decode(sound(130))


@pytest.fixture
def call():
    service = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=service.serve_forever, daemon=True).start()

    def send(path, body):
        connection = http.client.HTTPConnection("127.0.0.1", service.server_port, timeout=120)
        connection.request("POST", path, body)
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    yield send
    service.shutdown()


@has_model
def test_silence_and_noise_do_not_become_words(call):
    assert call("/transcribe", sound(4)) == (200, {"text": "", "seconds": pytest.approx(4, abs=1)})
    assert call("/transcribe", sound(4, level=0.05))[1]["text"] == ""


@has_model
def test_service_explains_and_survives_bad_audio(call):
    assert call("/transcribe", b"lixo") == (422, {"error": "O áudio não pôde ser lido."})
    assert call("/outra", b"x")[0] == 404
    assert call("/transcribe", sound(1))[0] == 200


def test_without_model(call, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "MODEL_DIR", str(tmp_path))
    assert call("/transcribe", b"x")[0] == 503


@has_model
@pytest.mark.skipif("SPEECH" not in os.environ, reason="sem fala gravada")
def test_real_speech():
    """SPEECH é uma pasta com pares fala.wav e fala.txt."""
    for path in sorted(Path(os.environ["SPEECH"]).glob("*.wav")):
        found = transcribe.transcribe(path.read_bytes())["text"].lower()
        for word in path.with_suffix(".txt").read_text().split():
            assert word in found, (path.name, found)
