const dateTime = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short",
  timeStyle: "short",
  timeZone: "America/Sao_Paulo",
});

export const formatDate = (value: string | number) =>
  dateTime.format(new Date(typeof value === "number" ? value * 1000 : value));

const zone = "America/Sao_Paulo";
const clock = new Intl.DateTimeFormat("pt-BR", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: zone,
});

export const formatTime = (value: string) => clock.format(new Date(value));

/** Dia no fuso de São Paulo, no formato "2026-12-31". */
export const localDay = (value: string) =>
  new Date(value).toLocaleDateString("sv-SE", { timeZone: zone });

/** Dia e hora de Brasília como instante. O Brasil não usa horário de verão desde 2019. */
export function toInstant(day: string, time: string, plusDays = 0) {
  const moment = new Date(`${day}T${time}:00-03:00`);
  moment.setUTCDate(moment.getUTCDate() + plusDays);
  return moment.toISOString();
}

/** Data sem hora, como "2026-12-31", sem deslocar o dia pelo fuso. */
export const formatDay = (value: string) => value.split("-").reverse().join("/");

export function formatSize(bytes: number) {
  const units = ["B", "KB", "MB", "GB"];
  let step = 0;
  while (bytes >= 1024 && step < units.length - 1) {
    bytes /= 1024;
    step += 1;
  }
  return `${bytes.toLocaleString("pt-BR", { maximumFractionDigits: step > 1 ? 1 : 0 })} ${units[step]}`;
}

export function describeDevice(agent: string) {
  const browser =
    [
      ["Edg/", "Edge"],
      ["OPR/", "Opera"],
      ["Firefox/", "Firefox"],
      ["Chrome/", "Chrome"],
      ["Safari/", "Safari"],
    ].find(([key]) => agent.includes(key))?.[1] ?? "Navegador";
  const system =
    [
      ["Android", "Android"],
      ["iPhone", "iPhone"],
      ["iPad", "iPad"],
      ["Windows", "Windows"],
      ["Mac OS", "macOS"],
      ["Linux", "Linux"],
    ].find(([key]) => agent.includes(key))?.[1] ?? "sistema desconhecido";
  return `${browser} em ${system}`;
}

export function formatUsd(value: string | number) {
  const amount = Number(value);
  const digits = amount > 0 && amount < 0.1 ? 4 : 2;
  return `US$ ${amount.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

export function formatDuration(seconds: number) {
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
  const hours = Math.floor(seconds / 3600);
  return hours < 48 ? `${hours} h ${Math.floor((seconds % 3600) / 60)} min` : `${Math.floor(hours / 24)} dias`;
}
