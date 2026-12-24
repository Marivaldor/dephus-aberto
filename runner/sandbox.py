"""Roda um script e termina. Cada execução é um processo novo, com um Python novo.

O script roda em WebAssembly sem nenhuma permissão: não há pasta, rede, processo nem variável de
ambiente para acessar. Só entram os dados do pedido, pela entrada padrão, e só sai o resultado.

python sandbox.py compile <python.wasm> <compilado>
python sandbox.py run <compilado>       pedido em JSON na entrada, resposta em JSON na saída
"""

import json
import resource
import sys
import tempfile
import time
from pathlib import Path

from wasmtime import (
    Config,
    Engine,
    ExitTrap,
    Linker,
    Module,
    Store,
    Trap,
    WasiConfig,
    WasmtimeError,
)

FUEL = 40_000_000_000  # instruções: cerca de 5 segundos de cálculo
MEMORY = 128 * 1024**2
MAX_OUTPUT = 256 * 1024

# Roda dentro do WebAssembly. O script só pode estragar o próprio resultado.
HARNESS = """
import io, json, sys, traceback
request = json.load(sys.stdin)
real, sys.stdout = sys.stdout, io.StringIO()
scope = {"__name__": "skill"}
try:
    exec(compile(request["script"], "main.py", "exec"), scope)
    if not callable(scope.get("run")):
        raise TypeError("O script precisa ter a função run(entrada, dados).")
    output = scope["run"](request["input"], request["data"])
    answer = {"ok": True, "output": output}
    text = json.dumps(answer, ensure_ascii=False, allow_nan=False)
except MemoryError:
    text = json.dumps({"ok": False, "error": "O script passou do limite de memória."})
except BaseException as exc:
    lines = [f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename == "main.py"]
    where = f" (linha {lines[-1]})" if lines else ""
    message = f"{type(exc).__name__}: {exc}{where}"[:500]
    text = json.dumps({"ok": False, "error": message}, ensure_ascii=False)
real.write(text)
"""


def _engine() -> Engine:
    config = Config()
    config.consume_fuel = True
    return Engine(config)


def compile_module(source: str, target: str) -> None:
    module = Module.from_file(_engine(), source)
    partial = Path(f"{target}.parte")
    partial.write_bytes(module.serialize())
    partial.rename(target)


def run(compiled: str, request: bytes) -> dict:
    engine = _engine()
    # Lido para a memória: o /tmp do contêiner não permite executar arquivos, e deve seguir assim.
    module = Module.deserialize(engine, Path(compiled).read_bytes())
    store = Store(engine)
    store.set_fuel(FUEL)
    store.set_limits(memory_size=MEMORY, instances=1, memories=1)
    linker = Linker(engine)
    linker.define_wasi()
    with tempfile.TemporaryDirectory() as folder:
        source, output = Path(folder, "pedido"), Path(folder, "resposta")
        source.write_bytes(request)
        wasi = WasiConfig()  # nenhuma pasta, rede ou variável é entregue
        wasi.argv = ["python", "-I", "-X", "utf8", "-c", HARNESS]
        wasi.stdin_file, wasi.stdout_file = str(source), str(output)
        store.set_wasi(wasi)
        try:
            start = linker.instantiate(store, module).exports(store)["_start"]
            # Só agora: preparar o módulo usa um arquivo em memória maior que este limite.
            resource.setrlimit(resource.RLIMIT_FSIZE, (1024**2, 1024**2))
            start(store)
        except ExitTrap:
            pass
        except (Trap, WasmtimeError) as exc:
            if store.get_fuel() == 0:
                return {"ok": False, "error": "O script passou do limite de tempo de cálculo."}
            print(str(exc).strip().splitlines()[-1][:200], file=sys.stderr)
            return {"ok": False, "error": "O script foi interrompido pelo isolamento."}
        if output.stat().st_size > MAX_OUTPUT:
            return {"ok": False, "error": "O resultado é grande demais."}
        try:
            answer = json.loads(output.read_bytes())
        except ValueError:
            return {"ok": False, "error": "O script terminou sem devolver um resultado."}
    if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):
        return {"ok": False, "error": "O script terminou sem devolver um resultado."}
    if answer["ok"]:
        return {"ok": True, "output": answer.get("output")}
    return {"ok": False, "error": str(answer.get("error"))[:600]}


if __name__ == "__main__":
    if sys.argv[1] == "compile":
        compile_module(*sys.argv[2:])
    else:
        # Segunda barreira, fora do WebAssembly.
        resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
        started = time.monotonic()
        result = run(sys.argv[2], sys.stdin.buffer.read())
        result["ms"] = round((time.monotonic() - started) * 1000)
        json.dump(result, sys.stdout)
