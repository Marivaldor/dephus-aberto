import type { Metadata } from "next";

import { SignIn } from "./sign-in";

export const metadata: Metadata = { title: "Entrar" };

export default function Page() {
  return <SignIn />;
}
