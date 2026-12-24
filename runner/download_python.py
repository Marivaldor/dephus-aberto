"""Baixa o Python 3.12 compilado para WASI (VMware Labs, licenças PSF e Apache 2.0).

O pacote é conferido por SHA-256. Mesmo assim, o interpretador roda dentro do isolamento, como
o script: um interpretador adulterado também não alcançaria arquivos, rede ou segredos.
"""

import hashlib
import io
import sys
import tarfile
import urllib.request
from pathlib import Path

URL = "https://registry.npmjs.org/@antonz/python-wasi/-/python-wasi-3.12.0.tgz"
SHA256 = "4dd16bb7749748d5cf712828e2ea999eff33e254cecf9f1b7a153cbdf9cd9628"

target = Path(sys.argv[1])
target.mkdir(parents=True, exist_ok=True)
with urllib.request.urlopen(URL, timeout=120) as response:
    data = response.read()
if hashlib.sha256(data).hexdigest() != SHA256:
    sys.exit("O arquivo baixado não é o esperado.")
with tarfile.open(fileobj=io.BytesIO(data)) as package:
    for name in ("dist/python.wasm", "LICENSE"):
        content = package.extractfile(f"package/{name}").read()
        (target / Path(name).name).write_bytes(content)
