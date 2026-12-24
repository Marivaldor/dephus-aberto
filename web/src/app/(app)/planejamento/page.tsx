import type { Metadata } from "next";
import { Suspense } from "react";

import { Plans } from "./plans";

export const metadata: Metadata = { title: "Planejamento" };

export default function Page() {
  return (
    <Suspense>
      <Plans />
    </Suspense>
  );
}
