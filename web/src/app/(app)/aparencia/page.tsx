"use client";

import { useState } from "react";

import { Avatar, type Mood, useLook } from "@/components/avatar";
import { Stage } from "@/components/stage";
import { Notice } from "@/components/ui";
import type { AvatarLook } from "@/lib/api";
import { cn } from "@/lib/cn";

const CHOICES = [
  {
    part: "color",
    title: "Cor",
    note: "Pinta também o painel e o aplicativo.",
    options: [
      ["buriti", "Buriti"],
      ["ipe", "Ipê"],
      ["guara", "Guará"],
      ["arara", "Arara"],
      ["quaresmeira", "Quaresmeira"],
      ["jabuticaba", "Jabuticaba"],
    ],
  },
  {
    part: "eyes",
    title: "Olhos",
    options: [
      ["redondos", "Redondos"],
      ["pontinhos", "Pontinhos"],
      ["risonhos", "Risonhos"],
    ],
  },
  {
    part: "accessory",
    title: "Acessório",
    options: [
      ["nenhum", "Nenhum"],
      ["broto", "Broto"],
      ["oculos", "Óculos"],
      ["fones", "Fones"],
      ["chapeu", "Chapéu"],
    ],
  },
] as const;

const MOODS: { mood: Mood; label: string; note: string }[] = [
  { mood: "pensando", label: "Trabalhando", note: "Prepara uma resposta ou usa uma ferramenta." },
  { mood: "ouvindo", label: "Ouvindo", note: "O microfone está ligado." },
  { mood: "falando", label: "Falando", note: "Lê a resposta em voz alta." },
  { mood: "pedindo", label: "Mão levantada", note: "Precisa da sua aprovação." },
  { mood: "dormindo", label: "Dormindo", note: "A parada geral está ativa." },
];

export default function AppearancePage() {
  const { look, change } = useLook();
  const [error, setError] = useState("");

  async function choose(part: Partial<AvatarLook>) {
    setError("");
    try {
      await change(part);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  return (
    <>
      <Stage mood="pronto">
        <h1 className="font-display text-4xl font-semibold tracking-tight sm:text-5xl">Aparência</h1>
        <p className="mt-3 max-w-sm text-lg text-pretty">
          Escolha a cara do Dephus. Ela vale aqui e no aplicativo.
        </p>
      </Stage>
      <div className="mt-8 space-y-9">
        {error && <Notice>{error}</Notice>}
        {CHOICES.map(({ part, title, options, ...rest }) => (
          <fieldset key={part}>
            <legend className="font-display text-xl font-semibold">{title}</legend>
            {"note" in rest && <p className="mt-1 text-sm text-muted">{rest.note}</p>}
            <div className="mt-3 flex flex-wrap gap-3">
              {options.map(([value, label]) => {
                const option = { ...look, [part]: value } as AvatarLook;
                return (
                  <label
                    key={value}
                    data-cor={option.color}
                    className={cn(
                      "w-28 cursor-pointer overflow-hidden rounded-xl border-2 text-center font-display font-medium has-focus-visible:outline-2 has-focus-visible:outline-offset-2",
                      look[part] === value ? "border-accent" : "border-transparent hover:border-line",
                    )}
                  >
                    <input
                      type="radio"
                      name={part}
                      value={value}
                      checked={look[part] === value}
                      onChange={() => void choose({ [part]: value })}
                      className="sr-only"
                    />
                    <span className="flex justify-center bg-stage pt-4">
                      <Avatar look={option} className="w-20" />
                    </span>
                    <span className="block py-2">{label}</span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        ))}
        <section aria-label="O que cada expressão diz">
          <h2 className="font-display text-xl font-semibold">O que cada expressão diz</h2>
          <ul className="mt-3 grid gap-x-8 gap-y-5 sm:grid-cols-2">
            {MOODS.map(({ mood, label, note }) => (
              <li key={mood} className="flex items-end gap-4 border-b border-line">
                <Avatar mood={mood} className="w-16" />
                <span className="self-center pb-1">
                  <span className="block font-display font-semibold">{label}</span>
                  <span className="block text-sm text-muted">{note}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}
