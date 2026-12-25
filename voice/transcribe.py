"""Transcreve um áudio recebido pela entrada padrão. Roda em um processo que termina em seguida:
o modelo não ocupa memória entre dois ditados, e um áudio malformado só derruba este processo."""

import io
import json
import os
import sys

import av
import numpy as np

RATE = 16_000
MAX_SECONDS = 125  # a tela para em dois minutos
MODEL_DIR = os.environ.get("MODEL_DIR", "/model")
THREADS = int(os.environ.get("VOICE_THREADS", "2"))


class Unusable(Exception):
    """O motivo é mostrado ao dono."""


def decode(data: bytes) -> np.ndarray:
    """Áudio em um canal, 16 kHz. Para ao passar do limite, sem abrir o resto."""
    parts, size = [], 0
    resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    try:
        with av.open(io.BytesIO(data)) as container:
            if not container.streams.audio:
                raise Unusable("O arquivo não tem áudio.")
            for frame in container.decode(audio=0):
                for piece in resampler.resample(frame):
                    parts.append(piece.to_ndarray().reshape(-1))
                    size += parts[-1].size
                if size > MAX_SECONDS * RATE:
                    raise Unusable("O áudio passa de dois minutos.")
            parts += [piece.to_ndarray().reshape(-1) for piece in resampler.resample(None)]
    except (av.error.FFmpegError, ValueError) as exc:
        raise Unusable("O áudio não pôde ser lido.") from exc
    if not parts:
        raise Unusable("O áudio está vazio.")
    return np.concatenate(parts).astype(np.float32) / 32768


def transcribe(data: bytes) -> dict:
    audio = decode(data)
    from faster_whisper import WhisperModel  # só depois de saber que o áudio serve

    model = WhisperModel(MODEL_DIR, device="cpu", compute_type="int8", cpu_threads=THREADS)
    # Sem o filtro de voz, o modelo inventa frases no silêncio.
    segments, _ = model.transcribe(
        audio, language="pt", vad_filter=True, condition_on_previous_text=False
    )
    text = " ".join(segment.text.strip() for segment in segments).strip()
    return {"text": text, "seconds": round(audio.size / RATE, 1)}


if __name__ == "__main__":
    try:
        result = transcribe(sys.stdin.buffer.read())
    except Unusable as exc:
        result = {"error": str(exc)}
    sys.stdout.write(json.dumps(result))
