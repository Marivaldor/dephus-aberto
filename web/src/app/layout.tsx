import "./globals.css";

import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import type { Metadata } from "next";
import { cookies, headers } from "next/headers";
import localFont from "next/font/local";
import type { ReactNode } from "react";

const gabarito = localFont({
  src: "./fonts/gabarito.woff2",
  weight: "400 900",
  variable: "--font-gabarito",
});

const COLORS = ["buriti", "ipe", "guara", "arara", "quaresmeira", "jabuticaba"];

export const metadata: Metadata = {
  title: { default: "Dephus", template: "%s · Dephus" },
  description: "Assistente pessoal",
  robots: { index: false, follow: false },
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  await headers(); // renderização por requisição, necessária para o nonce da CSP
  const color = (await cookies()).get("dephus_cor")?.value ?? "";
  return (
    <html
      lang="pt-BR"
      data-cor={COLORS.includes(color) ? color : COLORS[0]}
      className={`${GeistSans.variable} ${GeistMono.variable} ${gabarito.variable}`}
      suppressHydrationWarning // a cor pode mudar assim que o servidor responde
    >
      <body className="min-h-dvh font-sans antialiased">{children}</body>
    </html>
  );
}
