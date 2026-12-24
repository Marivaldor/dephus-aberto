import type { Metadata } from "next";
import { Suspense } from "react";

import { Files } from "./files";

export const metadata: Metadata = { title: "Arquivos" };

export default function Page() {
  return (
    <Suspense>
      <Files />
    </Suspense>
  );
}
