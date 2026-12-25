import time

import pytest

from apps.core.source import hide

LOCK = "valor-Ficticio#1"


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("a.py", "SECRET_KEY = '@'"),
        ("a.py", 'SECRET_KEY = config("SECRET_KEY", default="@")'),
        ("a.py", "SECRET_KEY = config('SECRET_KEY', cast=str, default='@')"),
        ("a.py", 'SECRET_KEY = config(\n    "SECRET_KEY",\n    default="@",\n)'),
        ("a.py", 'X = os.environ.get("DB_PASSWORD", "@")'),
        ("a.py", 'X = os.getenv("API_KEY") or "@"'),
        ("a.py", '"PASSWORD": config("DB_PASS", default="@"),'),
        ("a.py", 'DATABASES = {"default": {"PASSWORD": "@"}}'),
        ("a.py", 'SECRET_KEY_FALLBACKS = [\n    "@",\n    "@",\n]'),
        ("a.py", 'token: str = "@"'),
        ("a.py", 'conectar(user="ana", password="@")'),
        ("a.py", 'app.config["SECRET_KEY"] = b"@"'),
        ("a.py", 'senha = """@"""'),
        ("a.py", 'if password == "@":'),
        ("a.py", 'API_KEY = ("@"\n    "@")'),
        ("a.py", 'chave = Fernet(b"@")'),
        ("a.ts", "const apiKey: string = `@`;"),
        ("a.ts", 'const dbPassword = process.env.DB_PASSWORD || "@";'),
        ("a.js", "headers: { Authorization: '@' }"),
        ("a.json", '{"client_secret": "@", "user": "ana"}'),
        ("a.yml", "    password: @  # comentário"),
        ("a.yml", "    - POSTGRES_PASSWORD=@"),
        (".env.example", "export API_TOKEN=@"),
        ("Dockerfile", "ENV DB_PASSWORD=@"),
        ("a.xml", "<password>@</password>"),
        ("README.md", "SENHA=@"),
    ],
)
def test_written_secrets_are_hidden_and_come_back(path, text):
    value = LOCK.replace("#", "-")
    source = text.replace("@", value)
    found = hide(source, path)
    assert value not in found.text and "OCULTO_" in found.text
    assert found.restore(found.text) == source
    assert "ana" in found.text or "ana" not in source


@pytest.mark.parametrize(
    "text",
    [
        'x = "postgres://ana:abc123def@banco/loja"',
        'x = "django-insecure-abc123def"',
        'x = "Bearer abc123defabc123def"',
    ],
)
def test_known_formats_are_hidden_under_any_name(text):
    assert "abc123def" not in hide(text, "a.py").text


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("a.py", 'SECRET_KEY = config("SECRET_KEY")'),
        ("a.py", 'SECRET_KEY = os.environ["SECRET_KEY"]'),
        ("a.py", "password = form.cleaned_data['password']"),
        ("a.py", 'password = forms.CharField(label="Senha")'),
        ("a.py", 'fields = ["username", "password", "email"]'),
        ("a.py", 'fields = ("password", "email")'),
        ("a.py", 'token = config("TOKEN", default="")'),
        ("a.py", "password = valor"),
        ("a.py", 'AUTH_PASSWORD_VALIDATORS = [{"NAME": "a.b"}]'),
        ("a.py", 'compass = "norte"'),
        ("a.py", 'DEBUG = config("DEBUG", default=True, cast=bool)'),
        ("a.html", '<input type="password" name="password" placeholder="Senha">'),
        ("a.yml", "token: ${{ secrets.TOKEN }}\npassword: ${SENHA}\nsecret: true"),
        ("a.yml", "secrets:\n  - banco"),
        ("README.md", "Senha: peça ao responsável"),
        ("a.py", 'url = "http://localhost:8000/a@b"'),
    ],
)
def test_ordinary_code_stays_as_it_is(path, text):
    found = hide(text, path)
    assert found.text == text and not found.values


def test_marks_belong_to_one_file():
    first, second = (hide('SENHA = "valor-ficticio"', path) for path in ("a.py", "b.py"))
    assert first.text != second.text
    assert first.restore(second.text) is None
    assert first.restore("OCULTO_00000000_1") is None
    assert "valor-ficticio" not in first.cover("falhou: 'valor-ficticio' != ''")
    # Um projeto que já traz o texto de um marcador não o confunde com um valor.
    mark = next(iter(first.values))
    text = f'x = "{mark}"\nSENHA = "valor-ficticio"'
    again = hide(text, "a.py")
    assert mark not in again.values and "valor-ficticio" not in again.text


def test_a_large_file_is_quick():
    started = time.monotonic()
    for piece in ("password", "a" * 50, "senha = ( ", '"token" ', "x://a:", "token\n", "pass: a "):
        hide(piece * (200_000 // len(piece)), "a.yml")
    assert time.monotonic() - started < 10
