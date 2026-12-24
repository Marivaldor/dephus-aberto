"""Baixa o modelo de busca da página oficial e confere cada arquivo. Usado ao montar a imagem.

Modelo: intfloat/multilingual-e5-small, licença MIT, versão compacta (int8) do próprio autor.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
BASE = f"https://huggingface.co/intfloat/multilingual-e5-small/resolve/{REVISION}"
FILES = {
    "model.onnx": (
        "onnx/model_qint8_avx512_vnni.onnx",
        "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    ),
    "sentencepiece.bpe.model": (
        "sentencepiece.bpe.model",
        "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    ),
}


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, (path, expected) in FILES.items():
        target = folder / name
        if not target.exists():
            urllib.request.urlretrieve(f"{BASE}/{path}", target)  # noqa: S310 (endereço fixo)
        with target.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        if digest != expected:
            target.unlink()
            sys.exit(f"{name} não confere com o arquivo esperado.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
