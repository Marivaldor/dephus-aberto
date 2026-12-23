#!/usr/bin/env python3
"""Conecta o seu plano do ChatGPT ao Dephus. Rode no seu computador, não no servidor.

Precisa só do Python 3.10 ou mais novo. Abre o navegador na página oficial da OpenAI, recebe o
resultado em 127.0.0.1 e grava um arquivo para você importar na tela "IA e custos".

    python conectar_chatgpt.py --host-id urn:uuid:...

Referência: https://developers.openai.com/siwc/token-sharing-open-source/sign-in
"""

import argparse
import base64
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

AUTHORIZE_URL = "https://auth.openai.com/api/accounts/authorize"
TOKEN_URL = "https://auth.openai.com/api/accounts/oauth/token"
RESOURCE = "https://api.openai.com/v1"
SCOPE = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
REGISTRATION = "dynamic_agent_client"
CALLBACK = "/auth/callback"
WAIT_SECONDS = 300


def wait_for_callback(server: HTTPServer, state: str) -> dict:
    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(url.query))
            valid = url.path == CALLBACK and secrets.compare_digest(
                query.get("state", "").encode(), state.encode()
            )
            if valid:
                result.update(query)
            self.send_response(200 if valid else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            text = "Pronto. Volte ao terminal." if valid else "Endereço desconhecido."
            self.wfile.write(text.encode())

        def log_message(self, *args):
            pass  # o endereço traz o código de login: nunca vai para o terminal

    server.RequestHandlerClass = Handler
    server.timeout = 1
    limit = time.monotonic() + WAIT_SECONDS
    while not result and time.monotonic() < limit:
        server.handle_request()
    return result


def exchange(form: dict) -> dict:
    data = urllib.parse.urlencode(form).encode()
    with urllib.request.urlopen(TOKEN_URL, data=data, timeout=30) as response:
        return json.load(response)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Conecta o plano do ChatGPT ao Dephus.")
    parser.add_argument("--host-id", required=True, help="identificador mostrado no Dephus")
    parser.add_argument("--client-id", default="", help="registro anterior, se houver")
    parser.add_argument("--port", type=int, default=1455)
    parser.add_argument("--saida", default="conexao-chatgpt.json")
    args = parser.parse_args(argv)

    state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    server = HTTPServer(("127.0.0.1", args.port), BaseHTTPRequestHandler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}{CALLBACK}"
    query = {
        "client_id": args.client_id or REGISTRATION,
        "ext_agent_host_id": args.host_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPE,
        "resource": RESOURCE,
        "state": state,
        "nonce": nonce,
        "code_challenge_method": "S256",
        "code_challenge": challenge.rstrip(b"=").decode(),
    }
    if not args.client_id:
        query["agent_name_hint"] = "Dephus"
    url = f"{AUTHORIZE_URL}?{urllib.parse.urlencode(query)}"
    print("Abrindo a página da OpenAI. Se não abrir, copie este endereço:\n" + url, flush=True)
    webbrowser.open(url)
    answer = wait_for_callback(server, state)
    server.server_close()

    if not answer:
        print("Tempo esgotado. Rode o comando de novo.")
        return 1
    if "code" not in answer:
        print("Login não autorizado:", answer.get("error", "sem detalhe"))
        return 1
    client_id = answer.get("client_id") or args.client_id
    if not client_id or (args.client_id and client_id != args.client_id):
        print("A OpenAI devolveu um registro diferente do esperado. Nada foi gravado.")
        return 1
    try:
        tokens = exchange(
            {
                "grant_type": "authorization_code",
                "client_id": client_id,
                "code": answer["code"],
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
                "resource": RESOURCE,
            }
        )
    except (urllib.error.URLError, ValueError) as exc:
        print("A OpenAI recusou a troca do código:", getattr(exc, "code", "sem resposta"))
        return 1
    fields = ("access_token", "refresh_token", "id_token", "expires_in", "scope")
    record = {"host_id": args.host_id, "client_id": client_id, "nonce": nonce}
    record.update({name: tokens[name] for name in fields if name in tokens})
    record.setdefault("scope", answer.get("scope", ""))
    if os.path.exists(args.saida):
        os.remove(args.saida)
    descriptor = os.open(args.saida, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        json.dump(record, file)
    print(f"\nArquivo gravado: {os.path.abspath(args.saida)}")
    print("Importe-o agora na tela IA e custos e depois apague-o. Ele dá acesso ao seu plano.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
