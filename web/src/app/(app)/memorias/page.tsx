import type { Metadata } from "next";
import { Suspense } from "react";

import { Memories } from "./memories";

export const metadata: Metadata = { title: "Memórias" };

export default function Page() {
  return (
    <Suspense>
      <Memories />
    </Suspense>
  );
}
