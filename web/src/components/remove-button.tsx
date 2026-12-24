"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";

import { Button, Notice } from "@/components/ui";
import { api } from "@/lib/api";

/** Exclui no segundo clique. */
export function RemoveButton({
  label,
  path,
  onRemoved,
}: {
  label: string;
  path: string;
  onRemoved: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    try {
      await api(path, "DELETE");
      onRemoved();
    } catch (cause) {
      setAsking(false);
      setError((cause as Error).message);
    }
  }

  return (
    <>
      <Button
        variant="danger"
        aria-label={asking ? "Confirmar exclusão" : label}
        onClick={() => (asking ? remove() : setAsking(true))}
        onBlur={() => setAsking(false)}
      >
        {asking ? "Confirmar" : <Trash2 className="size-4" aria-hidden />}
      </Button>
      {error && (
        <div className="basis-full">
          <Notice>{error}</Notice>
        </div>
      )}
    </>
  );
}
