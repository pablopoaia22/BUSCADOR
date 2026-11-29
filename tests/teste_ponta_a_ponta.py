"""Teste local completo: páginas locais com a estrutura das lojas + Chrome sem janela
+ servidor SMTP local que captura os e-mails. Rode: python tests/teste_ponta_a_ponta.py"""
import asyncio
import email
import functools
import http.server
import os
import sys
import tempfile
import threading
from email import policy
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from aiosmtpd.controller import Controller  # noqa: E402

PAGINAS = RAIZ / "tests" / "paginas"
recebidos = []


class Captura:
    async def handle_DATA(self, server, session, envelope):
        recebidos.append(email.message_from_bytes(envelope.content, policy=policy.default))
        return "250 OK"


def servir():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(PAGINAS))
    h.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}"


def main():
    base = servir()
    smtp = Controller(Captura(), hostname="127.0.0.1", port=8025)
    smtp.start()
    tmp = tempfile.mkdtemp()
    os.environ.update({
        "SMTP_HOST": "127.0.0.1", "SMTP_PORTA": "8025",
        "EMAIL_REMETENTE": "robo@teste.local", "EMAIL_SENHA_APP": "x", "EMAIL_DESTINO": "pablo@teste.local",
        "ARQUIVO_ESTADO": f"{tmp}/estado.json",
    })

    from buscador import coletor, config as config_mod, main as main_mod
    from buscador.lojas import LOJAS

    coletor.TIMEOUT_CARDS_MS = 4000
    mapa = {
        "mercadolivre": "ml.html", "amazon": "amazon.html", "carrefour": "carrefour.html",
        "magalu": "magalu.html", "americanas": "americanas.html",
        "casasbahia": "bloqueado.html", "pontofrio": "vazio.html", "kabum": "vazio.html",
    }
    for cod, arq in mapa.items():
        LOJAS[cod].urls = [f"{base}/{arq}"]

    original = config_mod.carregar

    def carregar_teste(*a, **k):
        cfg = original(*a, **k)
        cfg.avisar_loja_com_falha_apos_varreduras = 1  # força o aviso de loja com falha
        cfg.resumo_diario_hora = 0                     # força o resumo diário
        return cfg

    main_mod.config_mod.carregar = carregar_teste

    asyncio.run(main_mod.executar(duracao_min=1, uma_vez=True))
    n_primeira = len(recebidos)

    # segunda varredura: NÃO pode repetir o alerta das mesmas ofertas
    asyncio.run(main_mod.executar(duracao_min=1, uma_vez=True))
    smtp.stop()

    print("\n================ E-MAILS CAPTURADOS ================")
    for m in recebidos:
        print("ASSUNTO:", m["Subject"])
    alerta = next(m for m in recebidos if m["Subject"].startswith("🚨"))
    corpo = alerta.get_body(preferencelist=("plain",)).get_content()
    print("\n---- corpo do alerta (texto) ----\n" + corpo)
    html = alerta.get_body(preferencelist=("html",)).get_content()
    Path(tmp, "alerta.html").write_text(html, encoding="utf-8")
    print("HTML salvo em", Path(tmp, "alerta.html"))

    assert "Amazon" in alerta["Subject"] and "R$ 3.399,00" in alerta["Subject"], alerta["Subject"]
    for esperado in ["21x de R$ 190,43", "12x de R$ 283,25", "20x sem juros nos cartões carrefour",
                     "18x de R$ 222,21", "https://www.amazon.com.br/dp/B0TESTE001",
                     "https://www.mercadolivre.com.br/console-playstation-5-slim-digital-825gb/p/MLB40000002"]:
        assert esperado in corpo, esperado
    for proibido in ["Controle Dualsense", "VR2", "Pro 2TB", "Americanas"]:
        assert proibido not in corpo, proibido
    assert any("Casas Bahia" in m["Subject"] for m in recebidos), "faltou aviso de loja bloqueada"
    assert any("resumo diário" in m["Subject"] for m in recebidos), "faltou resumo"
    assert not any(m["Subject"].startswith("🚨") for m in recebidos[n_primeira:]), "alerta repetido!"
    print("\nTODAS AS VERIFICAÇÕES PASSARAM ✅")


if __name__ == "__main__":
    main()
