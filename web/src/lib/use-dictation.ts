"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

export const MAX_SECONDS = 120;
const KINDS = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];

export type DictationState = "parado" | "pedindo" | "ouvindo" | "transcrevendo";

function explain(cause: unknown): string {
  const name = (cause as DOMException)?.name;
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "O microfone está bloqueado neste navegador. Libere nas permissões do site ou continue por texto.";
  }
  if (name === "NotFoundError") return "Nenhum microfone encontrado. Continue por texto.";
  if (name === "NotReadableError") return "Outro programa está usando o microfone.";
  return (cause as Error).message || "Não foi possível gravar.";
}

/** Grava, manda transcrever no servidor do Dephus e devolve o texto para revisão. */
export function useDictation(slug: string, onText: (text: string) => void) {
  const [state, setState] = useState<DictationState>("parado");
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState("");
  // Cada gravação tem o seu número: o que chega de uma cancelada é ignorado.
  const turn = useRef(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const release = useRef<() => void>(() => undefined);

  const cancel = useCallback(() => {
    turn.current++;
    release.current();
    recorder.current = null;
    setState("parado");
  }, []);

  useEffect(
    () => () => {
      turn.current++;
      release.current();
    },
    [],
  );

  const finish = useCallback(() => {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }, []);

  const start = useCallback(async () => {
    const mine = ++turn.current;
    const current = () => mine === turn.current;
    setError("");
    if (!navigator.mediaDevices || typeof MediaRecorder === "undefined") {
      setError("O microfone só funciona por https ou em localhost, em um navegador atual.");
      return;
    }
    setState("pedindo");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      });
      const close = () => stream.getTracks().forEach((track) => track.stop());
      if (!current()) return close();

      const meter = new AudioContext();
      const analyser = meter.createAnalyser();
      meter.createMediaStreamSource(stream).connect(analyser);
      const samples = new Uint8Array(analyser.fftSize);
      const began = Date.now();
      const timer = setInterval(() => {
        const passed = Math.floor((Date.now() - began) / 1000);
        setSeconds(passed);
        analyser.getByteTimeDomainData(samples);
        setLevel(Math.min(1, Math.max(...samples.map((value) => Math.abs(value - 128))) / 64));
        if (passed >= MAX_SECONDS) finish();
      }, 150);
      release.current = () => {
        clearInterval(timer);
        close();
        void meter.close();
        release.current = () => undefined;
      };

      const kind = KINDS.find((option) => MediaRecorder.isTypeSupported(option));
      const media = new MediaRecorder(stream, { mimeType: kind, audioBitsPerSecond: 32_000 });
      const parts: Blob[] = [];
      media.ondataavailable = (event) => parts.push(event.data);
      media.onstop = async () => {
        release.current();
        if (!current()) return;
        setState("transcrevendo");
        try {
          const form = new FormData();
          form.append("audio", new Blob(parts, { type: media.mimeType }), "ditado");
          const path = `/api/v1/contexts/${slug}/dictation`;
          const { text } = await api<{ text: string }>(path, "POST", form);
          if (!current()) return;
          if (text) onText(text);
          else setError("Nenhuma fala reconhecida. Tente de novo, mais perto do microfone.");
        } catch (cause) {
          if (current()) setError((cause as Error).message);
        }
        if (current()) setState("parado");
      };
      recorder.current = media;
      media.start();
      setSeconds(0);
      setLevel(0);
      setState("ouvindo");
    } catch (cause) {
      release.current();
      if (!current()) return;
      setError(explain(cause));
      setState("parado");
    }
  }, [slug, onText, finish]);

  return { state, seconds, level, error, start, finish, cancel };
}
