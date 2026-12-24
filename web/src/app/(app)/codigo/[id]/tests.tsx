import { cn } from "@/lib/cn";
import type { FixDetail, TestOutcome, TestRun } from "@/lib/api";

const LABELS: Record<TestOutcome, string> = {
  passou: "Passou",
  falhou: "Falhou",
  erro: "Erro",
  pulado: "Pulado",
  nao_rodou: "Não rodou",
};

const bad = (outcome?: TestOutcome) => outcome === "falhou" || outcome === "erro";

function Outcome({ value }: { value?: TestOutcome }) {
  return (
    <span className={cn(bad(value) && "font-medium text-danger", !value && "text-muted")}>
      {value ? LABELS[value] : "Não existe"}
    </span>
  );
}

/** Uma execução só: a do projeto como está. */
export function Tests({ run }: { run: TestRun }) {
  const passed = run.rows.filter((row) => row.outcome === "passou").length;
  const others = run.rows.filter((row) => row.outcome !== "passou");
  return (
    <div className="max-w-2xl space-y-2">
      {run.note && <p>{run.note}</p>}
      {run.rows.length > 0 && (
        <p>
          {passed} de {run.rows.length} {run.rows.length === 1 ? "teste passa" : "testes passam"}.
        </p>
      )}
      {others.length > 0 && (
        <ul className="divide-y divide-line border-y border-line">
          {others.map((row) => (
            <li key={row.name} className="py-2.5 break-words">
              <code className="text-sm">{row.name}</code>: <Outcome value={row.outcome} />
              <Detail text={row.detail} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Detail({ text }: { text: string }) {
  if (!text) return null;
  return (
    <pre className="mt-1 max-h-48 overflow-auto text-xs whitespace-pre-wrap text-muted">{text}</pre>
  );
}

/** Os mesmos testes sem e com a correção. */
export function Comparison({ data }: { data: FixDetail }) {
  const before = new Map(data.before?.rows.map((row) => [row.name, row]));
  const after = new Map(data.after?.rows.map((row) => [row.name, row]));
  const names = [...new Set([...before.keys(), ...after.keys()])];
  const same = names.filter(
    (name) => before.get(name)?.outcome === "passou" && after.get(name)?.outcome === "passou",
  );
  const shown = names.filter((name) => !same.includes(name));
  const notes = [...new Set([data.before?.note, data.after?.note])].filter(Boolean);

  return (
    <div className="space-y-3">
      {notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
      {shown.length > 0 && (
        <table className="w-full max-w-3xl table-fixed text-left">
          <thead className="text-sm text-muted">
            <tr className="border-b border-line">
              <th className="py-2 font-medium">Teste</th>
              <th className="w-24 py-2 font-medium">Antes</th>
              <th className="w-24 py-2 font-medium">Depois</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line border-b border-line">
            {shown.map((name) => (
              <tr key={name} className="align-top">
                <td className="py-2.5 pr-3 break-words">
                  <code className="text-sm">{name}</code>
                  <Detail text={after.get(name)?.detail || before.get(name)?.detail || ""} />
                </td>
                <td className="py-2.5">
                  <Outcome value={before.get(name)?.outcome} />
                </td>
                <td className="py-2.5">
                  <Outcome value={after.get(name)?.outcome} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {same.length > 0 && (
        <p className="text-sm text-muted">
          {same.length === 1
            ? "Outro teste passava e continua passando."
            : `Outros ${same.length} testes passavam e continuam passando.`}
        </p>
      )}
    </div>
  );
}
