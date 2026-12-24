"""Transforma textos em vetores com um modelo local. Nenhum texto sai deste processo."""

import os
from pathlib import Path

# O número muda quando a receita abaixo muda: o backend então refaz os vetores guardados.
NAME = "multilingual-e5-small-1"
FOLDER = Path(os.environ.get("MODEL_DIR", "/model"))
MAX_TOKENS = 512
BATCH = 2  # lotes maiores não são mais rápidos e chegam a usar 170 MB a mais
# O modelo foi treinado com estes prefixos. Sem eles, a qualidade cai.
PREFIXES = {"query": "query: ", "passage": "passage: "}
START, PAD, END, UNKNOWN = 0, 1, 2, 3

# Este modelo dá nota alta a quase tudo (0,80 a 0,86 em nossos testes, ligado ou não ao assunto).
# Descontar a média de frases comuns separa o que é do assunto do que não é.
COMMON = {
    "query": [
        "Qual é o horário?",
        "Como faço isso?",
        "Quem é o responsável?",
        "Me explique melhor.",
        "Quanto custa?",
        "Onde fica?",
        "Por que isso acontece?",
        "Quando termina?",
        "O que é isso?",
        "Escreva um texto curto.",
        "Preciso de ajuda.",
        "Quais são as opções?",
        "Como resolver o problema?",
        "Qual a diferença entre os dois?",
        "Quantos dias faltam?",
        "Pode resumir?",
        "Liste os itens.",
        "Qual o valor total?",
        "Como está?",
        "O que devo fazer agora?",
        "Quem participou?",
        "Existe algum prazo?",
        "Compare as alternativas.",
        "Obrigado.",
    ],
    "passage": [
        "O céu amanheceu limpo.",
        "A empresa publicou o relatório anual.",
        "Ela comprou pão e café.",
        "O jogo terminou empatado.",
        "Este documento descreve as regras de uso.",
        "O preço subiu nos últimos meses.",
        "As crianças brincam no parque.",
        "O sistema apresentou uma falha.",
        "A música tocou no rádio.",
        "Os alunos leram o capítulo três.",
        "O prefeito inaugurou a ponte.",
        "Guarde o recibo em local seguro.",
        "A receita leva dois ovos.",
        "O trem parte às seis.",
        "O paciente recebeu alta.",
        "O artigo discute a economia do país.",
        "Clique no botão para continuar.",
        "O rio transbordou com a chuva.",
        "A reunião começa às dez.",
        "O filme foi gravado na praia.",
        "Preencha o formulário com seus dados.",
        "O juiz marcou a audiência.",
        "A fábrica produz peças de metal.",
        "O gato dormiu no sofá.",
    ],
}


class Embedder:
    def __init__(self, folder: Path = FOLDER):
        import onnxruntime
        import sentencepiece

        # O tokenizador original (SentencePiece) usa 50 MB. O `tokenizer.json` equivalente, 350 MB.
        self.pieces = sentencepiece.SentencePieceProcessor(
            model_file=str(folder / "sentencepiece.bpe.model")
        )
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = int(os.environ.get("READER_THREADS", "2"))
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False  # devolve a memória depois de cada lote
        self.session = onnxruntime.InferenceSession(
            str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.inputs = {item.name for item in self.session.get_inputs()}
        self.common = {
            kind: self._encode(kind, texts).mean(axis=0) for kind, texts in COMMON.items()
        }

    def _tokens(self, text: str) -> list[int]:
        # O modelo numera as peças uma posição adiante do SentencePiece.
        ids = [piece + 1 if piece else UNKNOWN for piece in self.pieces.encode(text)]
        return [START, *ids[: MAX_TOKENS - 2], END]

    def _encode(self, kind: str, texts: list[str]):
        import numpy as np

        rows = [self._tokens(PREFIXES[kind] + text.strip()) for text in texts]
        ids = np.full((len(rows), max(map(len, rows))), PAD, dtype=np.int64)
        for row, tokens in zip(ids, rows, strict=True):
            row[: len(tokens)] = tokens
        mask = (ids != PAD).astype(np.int64)
        feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        feed = {name: value for name, value in feed.items() if name in self.inputs}
        hidden = self.session.run(None, feed)[0]
        weights = mask[:, :, None].astype(np.float32)
        return _unit((hidden * weights).sum(axis=1) / weights.sum(axis=1))

    def __call__(self, kind: str, texts: list[str]) -> list[list[float]]:
        vectors = []
        for start in range(0, len(texts), BATCH):
            batch = self._encode(kind, texts[start : start + BATCH])
            vectors.extend(_unit(batch - self.common[kind]).astype(float).round(6).tolist())
        return vectors


def _unit(vectors):
    import numpy as np

    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def load() -> Embedder | None:
    """Sem os arquivos do modelo, o serviço continua lendo arquivos e a busca usa só palavras."""
    return Embedder() if (FOLDER / "model.onnx").exists() else None
