"""Roda um script e termina. Cada execução é um processo novo, com um Python novo.

O script roda em WebAssembly sem nenhuma permissão: não há pasta, rede, processo nem variável de
ambiente para acessar. Só entram os dados do pedido, pela entrada padrão, e só sai o resultado.

python sandbox.py compile <python.wasm> <compilado>
python sandbox.py run <compilado>       pedido em JSON na entrada, resposta em JSON na saída
python sandbox.py test <compilado>      o mesmo, para os testes de um projeto

Nos testes, o projeto é escrito em uma pasta temporária, a única que o WebAssembly enxerga, e só
para leitura. Ela é apagada no fim.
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
TEST_FUEL = 4 * FUEL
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

# Acha e roda os testes: classes do unittest e funções `test_*` sem parâmetros. O que depende de
# um pacote ausente é informado, nunca contado como aprovado.
TEST_HARNESS = """
import importlib.util, io, json, os, sys, traceback, unittest
root = "/projeto"
real, sys.stdout, sys.stderr = sys.stdout, io.StringIO(), io.StringIO()
sys.path[:0] = [root, root + "/src"]
os.environ["HOME"] = root
rows = []
def add(name, outcome, detail=""):
    rows.append({"name": name[:200], "outcome": outcome, "detail": detail.strip()[-1500:]})
def missing(exc):
    return f"Falta o pacote {exc.name}, que não existe neste ambiente."
def problem(exc):
    return "".join(traceback.format_exception(exc, limit=-4))
def attempt(name, action):
    try:
        action()
    except unittest.SkipTest as exc:
        add(name, "pulado", str(exc))
    except ModuleNotFoundError as exc:
        add(name, "nao_rodou", missing(exc))
    except AssertionError as exc:
        add(name, "falhou", problem(exc))
    except (Exception, SystemExit) as exc:
        add(name, "erro", problem(exc))
    else:
        add(name, "passou")
class Result(unittest.TestResult):
    def startTest(self, test):
        super().startTest(test)
        self.subs = []
    def addSuccess(self, test):
        add(test.id(), "passou")
    def addFailure(self, test, err):
        add(test.id(), "falhou", problem(err[1]))
    def addError(self, test, err):
        absent = isinstance(err[1], ModuleNotFoundError)
        add(test.id(), "nao_rodou" if absent else "erro",
            missing(err[1]) if absent else problem(err[1]))
    def addSkip(self, test, reason):
        add(test.id(), "pulado", reason)
    def addExpectedFailure(self, test, err):
        add(test.id(), "passou")
    def addUnexpectedSuccess(self, test):
        add(test.id(), "falhou", "Deveria falhar e passou.")
    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.addFailure(subtest, err)
for path in json.load(sys.stdin)["tests"]:
    name = path[:-3].replace("/", ".")
    os.chdir(root)
    folder = os.path.dirname(f"{root}/{path}")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    try:
        spec = importlib.util.spec_from_file_location(name, f"{root}/{path}")
        module = sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except unittest.SkipTest as exc:
        add(name, "pulado", str(exc))
        continue
    except ModuleNotFoundError as exc:
        # Um módulo do próprio projeto que não existe é erro do código, não do ambiente.
        own = os.path.exists(f"{root}/{exc.name.split('.')[0]}")
        add(name, *(("erro", problem(exc)) if own else ("nao_rodou", missing(exc))))
        continue
    except (Exception, SystemExit) as exc:
        add(name, "erro", problem(exc))
        continue
    unittest.defaultTestLoader.loadTestsFromModule(module).run(Result())
    for key, value in list(vars(module).items()):
        if not key.startswith("test") or not callable(value) or isinstance(value, type):
            continue
        if getattr(value, "__module__", "") != name:
            continue
        code = getattr(value, "__code__", None)
        if code is None or code.co_argcount or code.co_flags & 0x280:
            add(f"{name}.{key}", "nao_rodou", "Usa recursos do pytest que não existem aqui.")
        else:
            attempt(f"{name}.{key}", value)
real.write(json.dumps({"ok": True, "output": rows[:400]}, ensure_ascii=False))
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


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        target = (root / name).resolve()
        if not target.is_relative_to(root):
            raise ValueError("Caminho fora do projeto.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def run(compiled: str, request: bytes, files: dict[str, str] | None = None) -> dict:
    """Com `files`, roda os testes do projeto. Sem, roda o script de uma Skill."""
    testing = files is not None
    engine = _engine()
    # Lido para a memória: o /tmp do contêiner não permite executar arquivos, e deve seguir assim.
    module = Module.deserialize(engine, Path(compiled).read_bytes())
    store = Store(engine)
    store.set_fuel(TEST_FUEL if testing else FUEL)
    store.set_limits(memory_size=MEMORY, instances=1, memories=1)
    linker = Linker(engine)
    linker.define_wasi()
    with tempfile.TemporaryDirectory() as base:
        folder = str(Path(base).resolve())
        source, output = Path(folder, "pedido"), Path(folder, "resposta")
        source.write_bytes(request)
        wasi = WasiConfig()  # nenhuma rede ou variável é entregue, e nenhuma outra pasta
        if testing:
            project = Path(folder, "projeto")
            project.mkdir()
            _write(project, files)
            wasi.preopen_dir(str(project), "/projeto", fs_mutable=False)
        harness = TEST_HARNESS if testing else HARNESS
        wasi.argv = ["python", "-I", "-B", "-X", "utf8", "-c", harness]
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
                return {"ok": False, "error": "Passou do limite de tempo de cálculo."}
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
        testing = sys.argv[1] == "test"
        seconds = 50 if testing else 15
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
        started = time.monotonic()
        body, files = sys.stdin.buffer.read(), None
        if testing:
            order = json.loads(body)
            body, files = json.dumps({"tests": order["tests"]}).encode(), order["files"]
        result = run(sys.argv[2], body, files)
        result["ms"] = round((time.monotonic() - started) * 1000)
        json.dump(result, sys.stdout)
