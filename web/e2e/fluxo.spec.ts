import { execSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";

import { type Browser, expect, type Page, test } from "@playwright/test";

// Percorre a instalação real, com a conta de teste criada por `create_owner`.
const EMAIL = process.env.E2E_EMAIL ?? "";
const PASSWORD = process.env.E2E_PASSWORD ?? "";
// Comando que derruba o servidor de API no meio de uma resposta.
const INTERRUPT = process.env.E2E_INTERRUPT;
const SHOTS = process.env.E2E_SHOTS;

let secret = "";
let lastStep = 0;

/** Cada código só vale uma vez: espera o próximo intervalo de 30 s quando necessário. */
async function totp(): Promise<string> {
  let step = Math.floor(Date.now() / 30_000);
  while (step <= lastStep) {
    await new Promise((resolve) => setTimeout(resolve, 500));
    step = Math.floor(Date.now() / 30_000);
  }
  lastStep = step;
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = [...secret].map((c) => alphabet.indexOf(c).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const digest = createHmac("sha1", key).update(counter).digest();
  const offset = digest[19] & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

async function password(page: Page, value = PASSWORD) {
  await page.goto("/");
  await page.getByLabel("E-mail").fill(EMAIL);
  await page.getByLabel("Senha").fill(value);
  await page.getByRole("button", { name: "Entrar" }).click();
}

async function secondDevice(browser: Browser) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    colorScheme: "dark",
  });
  return context.newPage();
}

test("do primeiro acesso à auditoria", async ({ page, browser }) => {
  const problems: string[] = [];
  page.on("console", (message) => {
    if (/Content Security Policy|Hydration/i.test(message.text())) problems.push(message.text());
  });
  page.on("pageerror", (error) => problems.push(error.message));

  await password(page, "senha-errada-qualquer");
  await expect(page.getByText("E-mail ou senha incorretos.")).toBeVisible();
  await shot(page, "1-entrar");

  await password(page);
  await expect(page.getByRole("heading", { name: "Ative o segundo fator" })).toBeVisible();
  await page.goto("/contextos");
  await expect(page).toHaveURL(/entrar/);
  await page.getByLabel("Senha").fill(PASSWORD);
  await page.getByRole("button", { name: "Continuar" }).click();
  await page.getByText("Não consigo ler o QR code").click();
  secret = (await page.getByTestId("secret").innerText()).trim();
  await shot(page, "2-segundo-fator");
  await page.getByLabel("Código do aplicativo autenticador").fill(await totp());
  await page.getByRole("button", { name: "Ativar segundo fator" }).click();
  await expect(page.getByRole("listitem")).toHaveCount(10);
  const recovery = await page.getByRole("listitem").first().innerText();
  await shot(page, "3-recuperacao");
  await page.getByRole("button", { name: "Já guardei os códigos" }).click();
  await page.getByRole("link", { name: "Contextos", exact: true }).click();

  const work = page.getByRole("form", { name: /Profissional/ });
  await expect(work.getByText("Bloqueada neste contexto")).toBeVisible();
  await work.getByRole("checkbox", { name: "IA externa" }).check();
  await work.getByRole("button", { name: "Salvar alterações" }).click();
  await page.getByRole("dialog").getByRole("textbox").fill(await totp());
  await shot(page, "4-confirmacao");
  await page.getByRole("button", { name: "Confirmar alteração" }).click();
  await expect(work.getByRole("alert")).toBeVisible(); // falta a autorização formal
  await work.getByLabel("Autorização formal").fill("Parecer de teste 001/2026");
  await work.getByRole("button", { name: "Salvar alterações" }).click();
  await expect(work.getByRole("button", { name: "Salvar alterações" })).toBeHidden();
  await page.reload();
  await expect(work.getByRole("checkbox", { name: "IA externa" })).toBeChecked();
  await shot(page, "5-contextos");

  const phone = await secondDevice(browser);
  await password(phone);
  await phone.getByLabel("Código").fill(recovery);
  await phone.getByRole("button", { name: "Continuar" }).click();
  await expect(phone.getByRole("heading", { name: "Início", exact: true })).toBeVisible();
  await shot(phone, "6-celular");

  await page.getByRole("link", { name: "Sessões" }).click();
  await expect(page.getByRole("button", { name: "Encerrar", exact: true })).toHaveCount(1);
  await shot(page, "7-sessoes");
  await page.getByRole("button", { name: "Encerrar", exact: true }).click();
  await expect(page.getByRole("button", { name: "Encerrar", exact: true })).toHaveCount(0);
  await phone.goto("/auditoria");
  await expect(phone).toHaveURL(/entrar/);

  await page.getByRole("link", { name: "Auditoria" }).click();
  await expect(page.getByText("Contexto alterado")).toHaveCount(1);
  await expect(page.getByText("Sessão encerrada")).toHaveCount(1);
  await expect(page.getByText("Tentativa de entrada recusada")).toHaveCount(1);
  await shot(page, "8-auditoria");

  // Configura o modelo com falha simulada no principal, para exercitar a troca automática.
  await page.getByRole("link", { name: "IA e custos" }).click();
  await page.getByLabel("Modelo principal").selectOption("simulado:indisponivel");
  await page.getByLabel("Modelo reserva").selectOption("simulado:fluente");
  await page.getByRole("button", { name: "Salvar modelos e teto" }).click();
  const dialog = page.getByRole("dialog");
  const saved = page.getByRole("button", { name: "Salvar modelos e teto" });
  await expect(dialog.or(page.locator("button:disabled", { hasText: "Salvar modelos" }))).toBeVisible();
  if (await dialog.isVisible()) {
    await dialog.getByRole("textbox").fill(await totp());
    await page.getByRole("button", { name: "Confirmar alteração" }).click();
  }
  await expect(saved).toBeDisabled();

  await page.getByRole("link", { name: "Chat", exact: true }).click();
  await page.getByLabel("Mensagem").fill("Olá, **Dephus**");
  await page.getByLabel("Mensagem").press("Enter");
  const replies = page.getByRole("article", { name: "Resposta do Dephus" });
  await expect(replies.last()).toContainText("Você escreveu: Olá, Dephus");
  await expect(page.getByRole("button", { name: "Enviar" })).toBeVisible();

  // Recarregar no meio da resposta retoma do começo, sem perder nem repetir texto.
  await page.getByLabel("Mensagem").fill("agora uma resposta longa");
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(replies).toHaveCount(2);
  await expect(replies.last()).toContainText("simular uma resposta demorada");
  await page.reload();
  await expect(replies.last()).toContainText("Resposta simulada 2.");
  await shot(page, "9-chat");
  await page.getByRole("button", { name: "Parar", exact: true }).click();
  await expect(replies.last()).toContainText("Interrompida");
  expect((await replies.last().innerText()).match(/Resposta simulada/g)).toHaveLength(1);

  // Queda da conexão durante a resposta: a tela reconecta e continua.
  await page.getByLabel("Mensagem").fill("outra resposta longa");
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(replies).toHaveCount(3);
  await expect(replies.last()).toContainText("simular uma resposta demorada");
  if (INTERRUPT) execSync(INTERRUPT, { stdio: "ignore" });
  await expect(page.getByRole("button", { name: "Enviar" })).toBeVisible({ timeout: 40_000 });
  const complete = await replies.last().innerText();
  expect(complete.match(/Este trecho se repete/g)).toHaveLength(60);

  // Uma preferência dita em uma conversa vira sugestão, é confirmada e usada em outra.
  await page.getByRole("button", { name: "Nova conversa" }).click();
  await expect(page.getByRole("heading", { name: "Nova conversa" })).toBeVisible();
  await page.getByLabel("Mensagem").fill("Prefiro reuniões pela manhã");
  await page.getByLabel("Mensagem").press("Enter");
  await expect(replies).toHaveCount(1);
  await page.getByRole("link", { name: "1 memória para revisar" }).click({ timeout: 25_000 });
  const review = page.getByRole("region", { name: "Para revisar" });
  await expect(review.getByText("Prefiro reuniões pela manhã")).toBeVisible();
  await shot(page, "12-memorias-revisar");
  await review.getByRole("button", { name: "Confirmar" }).click();
  await expect(review).toBeHidden();
  await page.getByRole("button", { name: "Nova memória" }).click();
  await page.getByLabel("Texto da memória").fill("Projeto Alfa termina em março");
  await page.getByLabel("Tipo").selectOption("fato");
  await page.getByRole("button", { name: "Salvar memória" }).click();
  const active = page.getByRole("region", { name: "Ativas" });
  await expect(active.getByRole("listitem")).toHaveCount(2);

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Exportar" }).click();
  const exported = readFileSync(await (await download).path(), "utf8");
  expect(exported).toContain("Prefiro reuniões pela manhã");
  await page.getByLabel("Arquivo de memórias").setInputFiles({
    name: "MEMORY.md",
    mimeType: "text/markdown",
    buffer: Buffer.from(exported.replace("em março", "em abril") + "\n- Item novo do arquivo\n"),
  });
  const compare = page.getByRole("dialog");
  await expect(compare.getByText("Substitui: Projeto Alfa termina em março")).toBeVisible();
  await shot(page, "13-memorias-importar");
  await compare.getByRole("checkbox", { name: /Item novo/ }).uncheck();
  await compare.getByRole("button", { name: "Importar 1" }).click();
  await expect(active.getByText("Projeto Alfa termina em abril")).toBeVisible();
  await expect(page.getByText("Substituídas (1)")).toBeVisible();
  await shot(page, "14-memorias");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(390);
  await shot(page, "14-memorias-celular");
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.emulateMedia({ colorScheme: "light" });

  await page.getByRole("link", { name: "Chat", exact: true }).click();
  await page.getByLabel("Mensagem").fill("Qual o melhor horário?");
  await page.getByLabel("Mensagem").press("Enter");
  await expect(replies.last()).toContainText("Memórias consultadas: 2");
  await replies.last().getByText("Memórias consultadas").click();
  await expect(replies.last().getByRole("link", { name: /Conversa de/ })).toBeVisible();
  await shot(page, "15-chat-memorias");

  // Excluída, não aparece mais em nenhuma resposta.
  await page.getByRole("link", { name: "Memórias" }).click();
  const preference = active.getByRole("listitem").filter({ hasText: "Prefiro reuniões" });
  await preference.getByRole("button", { name: "Excluir" }).click();
  await preference.getByRole("button", { name: "Confirmar exclusão" }).click();
  await expect(preference).toHaveCount(0);
  await page.getByRole("link", { name: "Chat", exact: true }).click();
  await page.getByLabel("Mensagem").fill("E agora, qual horário?");
  await page.getByLabel("Mensagem").press("Enter");
  await expect(replies.last()).toContainText("Memórias consultadas: 1");
  await expect(replies.last()).not.toContainText("pela manhã");

  await page.getByLabel("Contexto", { exact: true }).selectOption("empresa");
  await expect(page.getByText("Nenhuma conversa neste contexto.")).toBeVisible();

  await page.getByRole("link", { name: "IA e custos" }).click();
  await expect(page.getByText("assistente / chat")).toBeVisible();
  const plan = page.getByRole("region", { name: "Plano do ChatGPT" });
  await expect(plan.locator("code")).toContainText("--host-id urn:uuid:");
  const program = page.waitForEvent("download");
  await plan.getByRole("link", { name: "baixe o programa" }).click();
  expect((await program).suggestedFilename()).toBe("conectar_chatgpt.py");
  const file = { name: "x.json", mimeType: "application/json", buffer: Buffer.from("não é json") };
  await plan.locator("input[type=file]").setInputFiles(file);
  await expect(plan.getByText("não é o que o programa")).toBeVisible();
  await shot(page, "10-ia");
  await page.getByRole("link", { name: "Empresa" }).click();
  await expect(page.getByText("Dados fictícios, criados")).toBeVisible();
  await expect(page.getByText("Caneca personalizada")).toBeVisible();
  await shot(page, "11-empresa");
  await page.getByRole("link", { name: "Auditoria" }).click();
  await expect(page.getByText("Modelo reserva acionado").first()).toBeVisible();

  // Monitoramento: a medição é do disco real; o limite de 1% garante o aviso.
  await page.getByRole("link", { name: "Tarefas" }).click();
  await page.getByLabel("Nova tarefa").fill("Renovar o certificado");
  await page.getByLabel("Prazo (opcional)").fill("2026-01-05");
  await page.getByRole("button", { name: "Adicionar" }).click();
  await expect(page.getByText("Atrasada, prazo era 05/01/2026")).toBeVisible();
  await shot(page, "16-tarefas");
  await page.getByRole("link", { name: "Monitoramento" }).click();
  await page.getByLabel("Silêncio começa").fill("00:00");
  await page.getByLabel("Silêncio termina").fill("00:00");
  await page.getByLabel("Avisos comuns por dia").fill("50");
  await page.getByRole("button", { name: "Salvar silêncio e limite" }).click();
  await expect(page.getByLabel("Avisos comuns por dia")).toHaveValue("50");
  await page.getByLabel("Limite de Espaço em disco").fill("1");
  await page.getByRole("button", { name: "Salvar", exact: true }).click();
  await expect(page.getByRole("button", { name: "Salvar", exact: true })).toHaveCount(0);
  const opened = page.getByRole("region", { name: "Situações em aberto" });
  await page.getByRole("button", { name: "Verificar agora" }).click();
  await expect(opened.getByText(/Disco do servidor em/)).toBeVisible({ timeout: 20_000 });
  await expect(opened.getByText("1 tarefa atrasada")).toBeVisible();
  await page.getByRole("button", { name: "Verificar agora" }).click();
  await page.waitForTimeout(3000);
  await shot(page, "17-monitoramento");
  await page.getByRole("link", { name: "Início" }).click();
  await expect(page.getByText(/Disco do servidor em/)).toHaveCount(1); // sem repetir o aviso
  await shot(page, "18-inicio");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.waitForTimeout(400);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await shot(page, "18-inicio-celular");
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.emulateMedia({ colorScheme: "light" });

  // Parada geral: um clique para parar, segundo fator para retomar.
  await page.getByRole("button", { name: "Parar tudo" }).click();
  await page.getByRole("button", { name: "Confirmar parada" }).click();
  await expect(page.getByText("Parada geral ativa")).toBeVisible();
  await page.getByRole("link", { name: "Aprovações" }).click();
  await expect(page.getByText(/Renovar o certificado \(era/)).toBeVisible();
  await shot(page, "19-aprovacoes");
  await page.getByRole("button", { name: "Aprovar" }).click();
  await expect(page.getByText(/A parada geral está ativa/)).toBeVisible();
  await page.getByRole("button", { name: "Retomar" }).click();
  await expect(
    page.getByText("Parada geral ativa").or(page.getByRole("dialog")).first(),
  ).toBeVisible();
  await page.waitForTimeout(1000);
  if (await page.getByRole("dialog").isVisible()) {
    await page.getByRole("dialog").getByRole("textbox").fill(await totp());
    await page.getByRole("button", { name: "Confirmar alteração" }).click();
  }
  await expect(page.getByText("Parada geral ativa")).toBeHidden();
  await page.getByRole("button", { name: "Aprovar" }).click();
  await expect(page.getByText(/1 tarefa reagendada para/)).toBeVisible({ timeout: 10_000 });
  await shot(page, "20-historico");

  await page.getByRole("button", { name: "Sair" }).click();
  await expect(page.getByLabel("E-mail")).toBeVisible();
  expect(problems).toEqual([]);
});
