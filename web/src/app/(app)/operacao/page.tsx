import type { Metadata } from "next";
import { Suspense } from "react";

import { Operation } from "./operation";

export const metadata: Metadata = { title: "Operação" };

export default function Page() {
  return (
    <Suspense>
      <Operation />
    </Suspense>
  );
}
