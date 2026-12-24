import type { Metadata } from "next";
import { Suspense } from "react";

import { Meetings } from "./meetings";

export const metadata: Metadata = { title: "Reuniões" };

export default function Page() {
  return (
    <Suspense>
      <Meetings />
    </Suspense>
  );
}
