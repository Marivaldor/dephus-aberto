"use client";

import { useEffect, useState } from "react";

import { Loading, Notice, PageHeader } from "@/components/ui";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";

const RESOURCES = {
  estoque: "Estoque",
  pedidos: "Pedidos",
  clientes: "Clientes",
  compras: "Compras",
  fornecedores: "Fornecedores",
  "documentos-fiscais": "Documentos fiscais",
};

const COLUMNS: Record<string, string> = {
  id: "Código",
  sku: "Código",
  number: "Número",
  name: "Nome",
  city: "Cidade",
  category: "Categoria",
  quantity: "Saldo",
  minimum: "Mínimo",
  unit_cost: "Custo",
  price: "Preço",
  customer_id: "Cliente",
  supplier_id: "Fornecedor",
  order_id: "Pedido",
  placed_on: "Data",
  expected_on: "Previsão",
  issued_on: "Emissão",
  status: "Situação",
  total: "Total",
  kind: "Tipo",
};

const MONEY = new Set(["unit_cost", "price", "total"]);
const NUMBERS = new Set([...MONEY, "quantity", "minimum"]);

function format(column: string, value: string | number) {
  if (MONEY.has(column)) {
    return Number(value).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }
  if (column.endsWith("_on")) return String(value).split("-").reverse().join("/");
  return value;
}

type Row = Record<string, string | number>;
type Result = { source: string; fictitious: boolean; rows: Row[] };

export default function CompanyPage() {
  const [resource, setResource] = useState("estoque");
  const [result, setResult] = useState<(Result & { resource: string }) | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    api<Result>(`/api/v1/empresa/${resource}`).then(
      (value) => {
        if (!current) return;
        setError("");
        setResult({ ...value, resource });
      },
      (cause: Error) => current && setError(cause.message),
    );
    return () => {
      current = false;
    };
  }, [resource]);

  const shown = result?.resource === resource ? result : null;
  const columns = Object.keys(shown?.rows[0] ?? {});

  return (
    <>
      <PageHeader title="Empresa">
        Consulta à gestão da loja, somente leitura. O ERP real entra aqui sem mudar esta tela.
      </PageHeader>
      {shown?.fictitious && (
        <div className="mb-5 max-w-2xl">
          <Notice tone="warn">
            Dados fictícios, criados para desenvolvimento. Nenhum vem da loja.
          </Notice>
        </div>
      )}
      <div className="mb-5 max-w-60">
        <Select label="Consultar" value={resource} onChange={(e) => setResource(e.target.value)}>
          {Object.entries(RESOURCES).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </Select>
      </div>
      {error && <Notice>{error}</Notice>}
      {!shown && !error && <Loading />}
      {shown && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-line text-muted">
              <tr>
                {columns.map((column) => (
                  <th
                    key={column}
                    className={`py-2 pr-5 font-medium whitespace-nowrap ${NUMBERS.has(column) ? "text-right" : ""}`}
                  >
                    {COLUMNS[column]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line tabular-nums">
              {shown.rows.map((row) => (
                <tr key={String(row[columns[0]])}>
                  {columns.map((column) => (
                    <td
                      key={column}
                      className={`py-2.5 pr-5 whitespace-nowrap ${NUMBERS.has(column) ? "text-right" : ""}`}
                    >
                      {format(column, row[column])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
