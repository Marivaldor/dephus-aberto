import type { Metadata } from "next";
import { Suspense } from "react";

import { Tasks } from "./tasks";

export const metadata: Metadata = { title: "Tarefas" };

export default function Page() {
  return (
    <Suspense>
      <Tasks />
    </Suspense>
  );
}
