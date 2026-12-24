import type { ReportSection } from "@/lib/api";

export function Report({ sections }: { sections: ReportSection[] }) {
  return (
    <div className="space-y-4">
      {sections.map((section) => (
        <div key={section.title}>
          <h3 className="text-sm font-medium">{section.title}</h3>
          {section.items.length === 0 ? (
            <p className="text-sm text-muted">Nada nas fontes consultadas.</p>
          ) : (
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm break-words">
              {section.items.map((item, position) => (
                <li key={position}>{item}</li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </div>
  );
}
