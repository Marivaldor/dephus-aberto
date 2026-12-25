"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

/** Texto corrido, sem os sinais de formatação e sem ler código ou endereços. */
export function speakable(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?(```|$)/g, " (trecho de código) ")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "endereço na tela")
    .replace(/^\s*\|?[\s:|-]{3,}\|?\s*$/gm, "")
    .replace(/^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+/gm, "")
    .replace(/[*_`~|]+/g, " ")
    .replace(/[ \t]+/g, " ")
    .trim();
}

/** Pedaços curtos: alguns navegadores param no meio de um texto longo. */
export function sentences(text: string, size = 200): string[] {
  const parts: string[] = [];
  for (const sentence of text.split(/(?<=[.!?:;])\s+|\n+/)) {
    let rest = sentence.trim();
    while (rest.length > size) {
      const cut = rest.lastIndexOf(" ", size);
      parts.push(rest.slice(0, cut > 0 ? cut : size));
      rest = rest.slice(cut > 0 ? cut : size).trim();
    }
    if (rest) parts.push(rest);
  }
  return parts;
}

const supported = () => typeof window !== "undefined" && "speechSynthesis" in window;

function subscribe(change: () => void) {
  if (!supported()) return () => undefined;
  window.speechSynthesis.addEventListener("voiceschanged", change);
  return () => window.speechSynthesis.removeEventListener("voiceschanged", change);
}

/** A melhor voz em português. A que manda o texto para fora só entra se o dono permitiu. */
function pick(online: boolean): SpeechSynthesisVoice | null {
  if (!supported()) return null;
  const usable = window.speechSynthesis
    .getVoices()
    .filter((voice) => /^pt\b/i.test(voice.lang) && (online || voice.localService));
  const score = (voice: SpeechSynthesisVoice) =>
    (/^pt[-_]br/i.test(voice.lang) ? 2 : 0) + (voice.localService ? 1 : 0);
  return usable.sort((a, b) => score(b) - score(a))[0] ?? null;
}

export function useSpeech(online: boolean) {
  // O navegador pode criar objetos novos a cada consulta: a comparação é pelo nome da voz.
  const name = useSyncExternalStore(subscribe, () => pick(online)?.name ?? "", () => "");
  const [speaking, setSpeaking] = useState(""); // código do que está sendo lido

  const stop = useCallback(() => {
    if (supported()) window.speechSynthesis.cancel();
    setSpeaking("");
  }, []);

  const speak = useCallback(
    (id: string, markdown: string) => {
      stop();
      const parts = sentences(speakable(markdown));
      const voice = pick(online);
      if (!voice || !parts.length) return;
      setSpeaking(id);
      parts.forEach((part, position) => {
        const speech = new SpeechSynthesisUtterance(part);
        speech.voice = voice;
        speech.lang = voice.lang;
        if (position === parts.length - 1) {
          speech.onend = () => setSpeaking((now) => (now === id ? "" : now));
        }
        speech.onerror = () => setSpeaking((now) => (now === id ? "" : now));
        window.speechSynthesis.speak(speech);
      });
    },
    [stop, online],
  );

  useEffect(() => {
    if (!speaking) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && stop();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [speaking, stop]);

  // Sair da tela cala a leitura.
  useEffect(() => () => void (supported() && window.speechSynthesis.cancel()), []);

  return { available: name !== "", speaking, speak, stop };
}
