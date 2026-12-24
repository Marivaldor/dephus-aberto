import type { Metadata } from "next";
import { Suspense } from "react";

import { Automations } from "./automations";

export const metadata: Metadata = { title: "Automações" };

export default function Page() {
  return (
    <Suspense>
      <Automations />
    </Suspense>
  );
}
