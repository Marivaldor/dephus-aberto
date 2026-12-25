"use client";

import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";

import { api, type AvatarLook } from "@/lib/api";
import { cn } from "@/lib/cn";

/** O que o Dephus está fazendo agora, na expressão do avatar. */
export type Mood =
  | "pronto"
  | "atento"
  | "ouvindo"
  | "pensando"
  | "falando"
  | "pedindo"
  | "dormindo";

export const DEFAULT_LOOK: AvatarLook = { color: "buriti", eyes: "redondos", accessory: "nenhum" };

const LookContext = createContext<{
  look: AvatarLook;
  change: (part: Partial<AvatarLook>) => Promise<void>;
}>({ look: DEFAULT_LOOK, change: async () => undefined });

export const useLook = () => useContext(LookContext);

const KEPT = "dephus_visual";

/** A última cara vista neste navegador, para não trocar de rosto a cada abertura. */
function kept(): AvatarLook {
  try {
    return { ...DEFAULT_LOOK, ...JSON.parse(localStorage.getItem(KEPT) ?? "{}") };
  } catch {
    return DEFAULT_LOOK;
  }
}

/** Pinta a página. O cookie leva a cor ao servidor, e a próxima abertura já nasce com ela. */
function paint(look: AvatarLook) {
  document.documentElement.dataset.cor = look.color;
  document.cookie = `dephus_cor=${look.color}; path=/; max-age=31536000; samesite=lax`;
  try {
    localStorage.setItem(KEPT, JSON.stringify(look));
  } catch {
    // Navegador sem armazenamento: a escolha continua vindo do servidor.
  }
}

/** Só é montado no navegador, depois da entrada. */
export function LookProvider({ children }: { children: ReactNode }) {
  const [look, setLook] = useState(kept);

  useEffect(() => {
    // Sem esta leitura o Dephus aparece com a cara padrão.
    api<AvatarLook>("/api/v1/avatar").then(
      (found) => {
        setLook(found);
        paint(found);
      },
      () => undefined,
    );
  }, []);

  const change = useCallback(async (part: Partial<AvatarLook>) => {
    const saved = await api<AvatarLook>("/api/v1/avatar", "PATCH", part);
    setLook(saved);
    paint(saved);
  }, []);

  return <LookContext value={{ look, change }}>{children}</LookContext>;
}

/**
 * O avatar é o D do logotipo deitado: o contorno é o corpo, e o vão da letra é o rosto.
 * A base é reta, sem folga embaixo, para ele se sentar em qualquer borda.
 * O aplicativo repete o desenho em app/lib/avatar.dart.
 */
export function Avatar({
  mood = "pronto",
  look: given,
  className,
}: {
  mood?: Mood;
  look?: AvatarLook;
  className?: string;
}) {
  const saved = useLook().look;
  const look = given ?? saved;
  const asleep = mood === "dormindo";
  return (
    <svg
      viewBox="-12 -18 144 128"
      aria-hidden
      data-humor={mood}
      data-cor={given?.color}
      className={cn("avatar block shrink-0 overflow-visible", className)}
    >
      <g className="posture">
        <ellipse cx="7" cy="88" rx="9" ry="13" className="fill-(--coat)" transform="rotate(18 7 88)" />
        {mood === "pedindo" ? (
          <rect x="97" y="34" width="17" height="58" rx="8.5" className="arm-up fill-(--coat)" />
        ) : (
          <ellipse cx="113" cy="88" rx="9" ry="13" className="fill-(--coat)" transform="rotate(-18 113 88)" />
        )}
        <path d="M14 104V56a46 46 0 0 1 92 0v48q0 6-6 6H20q-6 0-6-6z" className="fill-(--coat)" />
        <path d="M29 88V58a31 31 0 0 1 62 0v30q0 7-7 7H36q-7 0-7-7z" fill={FACE} />
        <g className="eyes">
          <g className={asleep ? undefined : "lids"}>
            {[47, 73].map((x) => (
              <Eye key={x} x={x} kind={asleep ? "fechados" : look.eyes} />
            ))}
          </g>
        </g>
        <Mouth mood={mood} />
        <Accessory kind={look.accessory} />
      </g>
      {asleep && (
        <text x="104" y="12" fontSize="24" fontWeight="700" className="fill-ink font-display">
          z
        </text>
      )}
    </svg>
  );
}

const FACE = "#fffdf6";
const INK = "#14201c";

function Eye({ x, kind }: { x: number; kind: string }) {
  if (kind === "fechados") {
    return (
      <path d={`M${x - 6} 61q6 6 12 0`} fill="none" stroke={INK} strokeWidth="3.4" strokeLinecap="round" />
    );
  }
  if (kind === "pontinhos") return <ellipse cx={x} cy="61" rx="4" ry="6.5" fill={INK} />;
  if (kind === "risonhos") {
    return (
      <path d={`M${x - 7} 64q7-10 14 0`} fill="none" stroke={INK} strokeWidth="4" strokeLinecap="round" />
    );
  }
  return (
    <>
      <circle cx={x} cy="61" r="8.5" fill={INK} />
      <circle cx={x + 2.8} cy="58" r="2.7" fill={FACE} />
    </>
  );
}

function Mouth({ mood }: { mood: Mood }) {
  if (mood === "falando") {
    return <ellipse cx="60" cy="80" rx="6.5" ry="5.5" fill={INK} className="mouth" />;
  }
  if (mood === "ouvindo") return <circle cx="60" cy="80" r="3.4" fill={INK} />;
  const line = { pensando: "M56 80h8", dormindo: "M57 80h6" }[mood as string] ?? "M53 77q7 7 14 0";
  return <path d={line} fill="none" stroke={INK} strokeWidth="3.4" strokeLinecap="round" />;
}

function Accessory({ kind }: { kind: AvatarLook["accessory"] }) {
  if (kind === "broto") {
    return (
      <g>
        <path d="M60 12Q61 4 59-3" fill="none" stroke="#3b7a33" strokeWidth="4" strokeLinecap="round" />
        <path d="M59-2C48-1 42-7 41-15 52-17 59-12 59-2z" fill="#5fae45" />
        <path d="M59-2c0-9 7-15 18-14C77-6 70 0 59-2z" fill="#7cc75c" />
      </g>
    );
  }
  if (kind === "oculos") {
    return (
      <g fill="none" stroke={INK} strokeWidth="3.4">
        <circle cx="46" cy="61" r="12.5" />
        <circle cx="74" cy="61" r="12.5" />
        <path d="M58.5 60q1.5-1.600 3 0M33.5 59 15 55M86.5 59l18.5-4" />
      </g>
    );
  }
  if (kind === "fones") {
    return (
      <g>
        <path d="M13 60a47 47 0 0 1 94 0" fill="none" stroke={INK} strokeWidth="6" />
        <rect x="3" y="50" width="17" height="30" rx="8" fill={INK} />
        <rect x="100" y="50" width="17" height="30" rx="8" fill={INK} />
      </g>
    );
  }
  if (kind === "chapeu") {
    return (
      <g>
        <path d="M36 24C36-4 42-12 60-12s24 8 24 36z" fill="#dca94f" />
        <path d="M35.5 15q24.5 6 49 0V26h-49z" className="fill-(--accent)" />
        <ellipse cx="60" cy="26" rx="52" ry="8" fill="#edc06b" />
      </g>
    );
  }
  return null;
}
