import { Section } from "@/components/ui/section";
import type { ResearchDetail, ResearchReport } from "@/lib/api";
import { formatDate } from "@/lib/format";

function Refs({ numbers }: { numbers: number[] }) {
  if (numbers.length === 0) return <span className="text-sm text-warn"> (sem fonte indicada)</span>;
  return numbers.map((number) => (
    <a
      key={number}
      href={`#fonte-${number}`}
      aria-label={`Fonte ${number}`}
      className="ml-1 text-sm text-accent underline"
    >
      [{number}]
    </a>
  ));
}

/** Endereço vindo de fora: só vira link se for uma página web. */
const isPage = (url: string) => /^https?:\/\//i.test(url);

export function Report({ data, report }: { data: ResearchDetail; report: ResearchReport }) {
  const lists: [string, string[]][] = [
    ["Incertezas", report.uncertainties],
    ["Lacunas", report.gaps],
    ["Próximos passos", report.next_steps],
  ];
  const cited = data.sources.filter((s) => data.findings.some((f) => f.source === s.number));
  return (
    <div className="max-w-3xl space-y-8 break-words">
      <Section title="Síntese">
        {report.summary.length === 0 && <p className="text-muted">Nada pôde ser concluído.</p>}
        <div className="space-y-3">
          {report.summary.map((part, position) => (
            <p key={position}>
              {part.text}
              <Refs numbers={part.sources} />
            </p>
          ))}
        </div>
      </Section>
      {report.divergences.length > 0 && (
        <Section title="Divergências">
          <ul className="space-y-4">
            {report.divergences.map((item, position) => (
              <li key={position} className="rounded-lg bg-warn-soft px-4 py-3">
                <p className="font-medium">{item.topic}</p>
                <ul className="mt-1 list-disc pl-5">
                  {item.positions.map((side, index) => (
                    <li key={index}>
                      {side.text}
                      <Refs numbers={[side.source]} />
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-sm">O que permanece incerto: {item.open}</p>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {lists.map(
        ([title, texts]) =>
          texts.length > 0 && (
            <Section key={title} title={title}>
              <ul className="list-disc space-y-1 pl-5">
                {texts.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            </Section>
          ),
      )}
      {cited.length > 0 && (
        <Section
          title="Fontes"
          note="Cada trecho foi conferido no texto da página. Isso não garante que a página esteja certa."
        >
          <ol className="space-y-4">
            {cited.map((source) => (
              <li key={source.number} id={`fonte-${source.number}`} className="break-inside-avoid">
                <p>
                  [{source.number}]{" "}
                  {isPage(source.url) ? (
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      className="font-medium underline"
                    >
                      {source.title || source.url}
                    </a>
                  ) : (
                    source.title || source.url
                  )}
                </p>
                <p className="text-sm break-all text-muted">{source.url}</p>
                <p className="text-sm text-muted">
                  Publicação: {source.published || "não informada"}. Consulta em{" "}
                  {formatDate(source.retrieved_at)}. Fonte{" "}
                  {source.primary ? "primária" : "secundária"}, segundo a IA.
                </p>
                {data.findings
                  .filter((finding) => finding.source === source.number)
                  .map((finding, position) => (
                    <blockquote
                      key={position}
                      className="mt-1.5 border-l-2 border-line pl-3 text-sm"
                    >
                      “{finding.quote}”
                    </blockquote>
                  ))}
              </li>
            ))}
          </ol>
        </Section>
      )}
    </div>
  );
}
