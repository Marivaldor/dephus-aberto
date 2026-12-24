import type { Metadata } from "next";
import { Suspense } from "react";

import { Researches } from "./researches";

export const metadata: Metadata = { title: "Pesquisas" };

export default function Page() {
  return (
    <Suspense>
      <Researches />
    </Suspense>
  );
}
