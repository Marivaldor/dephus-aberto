import type { Metadata } from "next";
import { Suspense } from "react";

import { Fixes } from "./fixes";

export const metadata: Metadata = { title: "Código" };

export default function Page() {
  return (
    <Suspense>
      <Fixes />
    </Suspense>
  );
}
