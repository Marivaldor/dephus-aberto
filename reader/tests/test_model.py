"""Qualidade com o modelo de verdade. Sem ele no disco, estes testes são pulados.

uv run python download_model.py /tmp/modelo && MODEL_DIR=/tmp/modelo uv run pytest

Textos fictícios. As perguntas quase não repetem palavras da resposta. O primeiro conjunto
serviu para escolher o corte; o segundo foi escrito depois, para conferir a escolha.
"""

import numpy as np
import pytest

import embed

CUT = 0.15  # igual a EMBEDDING_MIN_SIMILARITY no backend

if not (embed.FOLDER / "model.onnx").exists():
    pytest.skip("modelo não baixado", allow_module_level=True)

FIRST = (
    [  # pergunta e o trecho que responde
        (
            "Por quanto tempo tenho cobertura se o equipamento de projeção queimar?",
            "Garantia: a troca da lâmpada do projetor é coberta por dezoito meses.",
        ),
        (
            "Quanto tempo o bolo fica assando?",
            "Misture o fubá com o leite morno e leve ao forno por quarenta minutos.",
        ),
        (
            "Até quando posso morar no imóvel?",
            "O contrato de aluguel vence em 10 de março e pode ser renovado por mais um ano.",
        ),
        (
            "Quando é feita a cópia de segurança das máquinas?",
            "Backup do servidor: todos os dias às 3h15, com cópia cifrada guardada por 14 dias.",
        ),
        (
            "Com quanto tempo preciso avisar antes de sair de descanso?",
            "Para pedir férias, o colaborador deve avisar com trinta dias de antecedência.",
        ),
        (
            "De quanto em quanto tempo muda o acesso do wi-fi?",
            "A senha da rede sem fio deve ser trocada a cada noventa dias pela equipe de TI.",
        ),
        (
            "Quando meu pet precisa ser imunizado de novo?",
            "O cachorro Bidu tomou a vacina antirrábica em maio e precisa repetir em um ano.",
        ),
        (
            "Em quantos dias fica pronta a xícara com minha foto?",
            "Canecas personalizadas: prazo de produção de três dias úteis após aprovar a arte.",
        ),
        (
            "Que dia lavam as janelas do prédio?",
            "Limpeza dos vidros externos é feita às quartas-feiras, sempre por duas pessoas.",
        ),
        (
            "Como recebo de volta o que gastei no deslocamento a trabalho?",
            "Reembolso de viagem exige nota fiscal e deve ser solicitado em até cinco dias úteis.",
        ),
        (
            "Qual o máximo de RAM do computador portátil?",
            "O notebook modelo X200 aceita até 32 GB de memória e disco SSD de 2 TB.",
        ),
        (
            "Para onde ir se o prédio pegar fogo?",
            "Em caso de incêndio, use a escada e siga para o ponto de encontro no estacionamento.",
        ),
        (
            "Quando o app vai ser publicado?",
            "A reunião de diretoria decidiu adiar o lançamento do aplicativo para agosto.",
        ),
        (
            "Quando volto ao ortodontista?",
            "Consulta com a dentista Marta: retorno para ajuste do aparelho a cada seis semanas.",
        ),
        (
            "O equipamento contra fogo está na validade?",
            "O extintor do corredor B foi recarregado em janeiro e vence em doze meses.",
        ),
        (
            "A partir de que valor não pago a entrega?",
            "Frete grátis para compras acima de duzentos reais na região metropolitana.",
        ),
        (
            "Quando ligamos o gerador de energia para verificar?",
            "O gerador deve ser testado por quinze minutos toda primeira segunda-feira do mês.",
        ),
        (
            "Quanto pago por mês para treinar?",
            "A mensalidade da academia é de noventa reais, cobrada no dia cinco.",
        ),
        (
            "Me arrependi da compra, ainda dá para trocar?",
            "Para devolver um produto, o cliente tem sete dias corridos a partir do recebimento.",
        ),
        (
            "O que vou aprender no mês três?",
            "O plano de estudos prevê Python básico em fevereiro e bancos de dados em março.",
        ),
    ],
    [  # perguntas sem resposta nos trechos
        "Qual a capital da Austrália?",
        "Escreva um poema sobre o mar",
        "Quem ganhou a copa de 1994?",
        "Me explique a teoria da relatividade",
        "Olá, tudo bem?",
        "Traduza bom dia para o japonês",
        "Como está o tempo hoje?",
        "Me conte uma piada",
        "Qual a raiz quadrada de 144?",
        "Sugira nomes para um gato",
        "O que é fotossíntese?",
        "Resuma a história de Dom Casmurro",
        "Crie um exercício de violão",
        "Obrigado, até amanhã",
        "Quais filmes de terror você recomenda?",
        "Como funciona um motor a diesel?",
        "Me ajude a escrever um e-mail pedindo desculpas",
        "Qual a distância da Terra à Lua?",
    ],
)
SECOND = (
    [  # pergunta e o trecho que responde
        (
            "De quanto em quanto tempo limpo o aparelho que refresca a sala?",
            "O filtro do ar-condicionado precisa ser lavado a cada dois meses.",
        ),
        (
            "Posso pegar um livro emprestado às oito da noite?",
            "A biblioteca funciona de segunda a sexta, das nove às dezenove horas.",
        ),
        (
            "Quanto pago a mais se perder o vencimento?",
            "Multa por atraso no boleto: dois por cento, mais juros de um por cento ao mês.",
        ),
        (
            "Em que meses contamos os equipamentos de informática?",
            "O inventário dos computadores é conferido em junho e dezembro.",
        ),
        (
            "A internet travou, como reinicio o aparelho de fábrica?",
            "Para resetar o roteador, segure o botão traseiro por dez segundos.",
        ),
        (
            "Quando levo o veículo à oficina?",
            "O carro deve passar por revisão a cada dez mil quilômetros.",
        ),
        (
            "Quando é a confraternização da equipe?",
            "O jantar de fim de ano será no dia dezoito, com troca de presentes.",
        ),
        (
            "O que preciso para entrar no prédio como convidado?",
            "Visitantes devem apresentar documento e usar crachá na portaria.",
        ),
        (
            "Com que frequência coloco água no vaso?",
            "A planta da varanda deve ser regada duas vezes por semana.",
        ),
        (
            "Que horas tomo a medicação para hipertensão?",
            "O remédio de pressão é tomado pela manhã, em jejum.",
        ),
        (
            "Desisti da compra, quando o dinheiro volta?",
            "Pedidos cancelados antes do envio têm estorno em até sete dias.",
        ),
        (
            "Como será a avaliação do idioma?",
            "O curso de inglês terá prova oral no fim do semestre.",
        ),
    ],
    [  # perguntas sem resposta nos trechos
        "Qual o maior planeta do sistema solar?",
        "Escreva uma carta de amor",
        "Me dê três ideias de jogos para crianças",
        "Quem escreveu Hamlet?",
        "Bom dia!",
        "O que significa procrastinar?",
        "Calcule 15% de 380",
        "Como tocar bateria?",
        "Explique o que é inflação",
        "Resuma este texto para mim",
        "Quais são as cores do arco-íris?",
        "Me lembre de respirar fundo",
        "Conte a história do Brasil Império",
        "Qual sua opinião sobre xadrez?",
    ],
)


@pytest.fixture(scope="module")
def model():
    return embed.Embedder()


@pytest.mark.parametrize(("pairs", "unrelated"), [FIRST, SECOND])
def test_finds_by_meaning_and_ignores_other_subjects(model, pairs, unrelated):
    passages = np.array(model("passage", [passage for _, passage in pairs]))
    near = np.array(model("query", [question for question, _ in pairs])) @ passages.T
    order = np.argsort(-near, axis=1)
    top3 = sum(row in order[row, :3] for row in range(len(pairs)))
    found = (near.diagonal() >= CUT).sum()
    false = ((np.array(model("query", unrelated)) @ passages.T).max(axis=1) >= CUT).sum()
    print(f"entre os 3 primeiros: {top3}; acima do corte: {found}; de {len(pairs)}")
    print(f"assunto alheio acima do corte: {false} de {len(unrelated)}")
    assert top3 >= 0.8 * len(pairs)
    assert found >= 0.6 * len(pairs)
    assert false <= 0.2 * len(unrelated)


def test_long_and_strange_texts(model):
    vectors = np.array(model("passage", ["palavra " * 3000, "</s><pad> 😀 日本語", "a"]))
    assert vectors.shape == (3, 384)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-3)


def test_same_vector_alone_or_in_a_batch(model):
    alone = np.array(model("passage", ["Texto curto."]))
    batch = np.array(model("passage", ["Texto curto.", "Um texto bem mais comprido. " * 20]))
    assert alone[0] @ batch[0] > 0.98
