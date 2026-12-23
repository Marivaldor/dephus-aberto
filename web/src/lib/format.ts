const dateTime = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short",
  timeStyle: "short",
  timeZone: "America/Sao_Paulo",
});

export const formatDate = (value: string | number) =>
  dateTime.format(new Date(typeof value === "number" ? value * 1000 : value));

/** Data sem hora, como "2026-12-31", sem deslocar o dia pelo fuso. */
export const formatDay = (value: string) => value.split("-").reverse().join("/");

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
