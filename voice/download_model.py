"""Baixa o modelo de transcrição e confere cada arquivo. Usado ao montar a imagem.

Modelo: Whisper small, da OpenAI, licença MIT, convertido pela Systran para o CTranslate2.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

REVISION = "536b0662742c02347bc0e980a01041f333bce120"
BASE = f"https://huggingface.co/Systran/faster-whisper-small/resolve/{REVISION}"
FILES = {
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = folder / name
        if not target.exists():
            urllib.request.urlretrieve(f"{BASE}/{name}", target)  # noqa: S310 (endereço fixo)
        with target.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        if digest != expected:
            target.unlink()
            sys.exit(f"{name} não confere com o arquivo esperado.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
