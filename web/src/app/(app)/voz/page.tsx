"use client";

import { useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { RemoveButton } from "@/components/remove-button";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Recording, type Voice } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useSpeech } from "@/lib/speech";
import { useLoad } from "@/lib/use-load";

const PATH = "/api/v1/voice";

export default function VoicePage() {
  const { data, error, act } = useLoad<Voice>(PATH);
  const kept = useLoad<Recording[]>(`${PATH}/recordings`);
  const speech = useSpeech(data?.online_voices ?? false);
  const [clearing, setClearing] = useState(false);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;

  const save = async (change: Partial<Voice>) => {
    await act(() => api(PATH, "PATCH", change));
    await kept.reload();
  };

  return (
    <div className="space-y-9">
      <PageHeader title="Voz">
        Dite no chat, revise o texto e envie. A transcrição acontece no seu servidor: o áudio não vai
        para nenhuma empresa.
      </PageHeader>
      {(error || kept.error) && <Notice>{error || kept.error}</Notice>}

      <Section title="Ditado">
        <Toggle
          label="Mostrar o microfone no chat"
          checked={data.enabled}
          onChange={(enabled) => void save({ enabled })}
        />
      </Section>

      <Section title="Resposta falada">
        <div className="space-y-4">
          <Toggle
            label="Ler cada resposta nova em voz alta"
            note="Para calar, use o botão Parar leitura ou a tecla Esc. Ligar o microfone também cala."
            checked={data.read_aloud}
            onChange={(read_aloud) => void save({ read_aloud })}
          />
          <Toggle
            label="Permitir vozes on-line do navegador"
            note="Algumas vozes enviam o texto lido à empresa do navegador. Desligado, só valem as instaladas no aparelho. Contexto sem autorização formal nunca usa voz on-line."
            checked={data.online_voices}
            onChange={(online_voices) => void save({ online_voices })}
          />
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="outline"
              disabled={!speech.available}
              onClick={() =>
                speech.speaking
                  ? speech.stop()
                  : speech.speak("teste", "Olá. Esta é a voz que vai ler as respostas do Dephus.")
              }
            >
              {speech.speaking ? "Parar leitura" : "Ouvir um exemplo"}
            </Button>
            {!speech.available && (
              <p className="text-sm text-muted">
                Este navegador não tem uma voz em português{data.online_voices ? "" : " instalada"}.
              </p>
            )}
          </div>
        </div>
      </Section>

      <Section
        title="Áudio gravado"
        note="Guardar serve para conferir uma transcrição. O áudio fica cifrado e é apagado ao fim do prazo. Em contexto sem autorização formal, nunca é guardado."
      >
        <div className="max-w-xs">
          <Select
            label="Por quanto tempo guardar"
            value={data.keep_days}
            onChange={(event) => void save({ keep_days: Number(event.target.value) })}
          >
            {data.keep_options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </div>
        {!!kept.data?.length && (
          <>
            <ul aria-label="Gravações" className="mt-5 divide-y divide-line border-y border-line">
              {kept.data.map((item) => (
                <li key={item.id} className="space-y-2 py-3">
                  <p className="wrap-anywhere">{item.text}</p>
                  <p className="text-sm text-muted">
                    {item.context}, {formatDate(item.created_at)}
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <audio
                      controls
                      preload="none"
                      aria-label="Áudio do ditado"
                      className="h-10 max-w-full"
                      src={`${PATH}/recordings/${item.id}`}
                    />
                    <RemoveButton
                      label="Apagar gravação"
                      path={`${PATH}/recordings/${item.id}`}
                      onRemoved={() => void kept.reload()}
                    />
                  </div>
                </li>
              ))}
            </ul>
            <Button
              variant="danger"
              className="mt-4"
              onClick={() => {
                setClearing(!clearing);
                if (clearing) void kept.act(() => api(`${PATH}/recordings`, "DELETE"));
              }}
              onBlur={() => setClearing(false)}
            >
              {clearing ? "Confirmar: apagar todas" : "Apagar todas"}
            </Button>
          </>
        )}
      </Section>
    </div>
  );
}

function Toggle({
  label,
  note,
  checked,
  onChange,
}: {
  label: string;
  note?: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex max-w-2xl items-start gap-3">
      <input
        type="checkbox"
        className="mt-1 size-4 shrink-0 accent-accent"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span>
        <span className="font-medium">{label}</span>
        {note && <span className="block text-sm text-muted">{note}</span>}
      </span>
    </label>
  );
}
