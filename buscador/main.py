"""Buscador de ofertas de PS5.

Uso:
  python -m buscador                    # monitora por 25 min (padrão do GitHub Actions)
  python -m buscador --duracao-min 60   # monitora por 60 min
  python -m buscador --uma-vez          # uma varredura e mostra o relatório
  python -m buscador --teste-email      # só manda um e-mail de teste
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time

from playwright.async_api import async_playwright

from . import config as config_mod
from .analise import avaliar, eh_console_ps5, reais
from .coletor import abrir_navegador, checar_pagina_produto, coletar_loja, novo_contexto, para_oferta
from .estado import Estado, agora, iso
from .lojas import LOJAS
from .notificacao import Notificador

PARALELO = 4


def log(msg: str) -> None:
    print(f"[{agora().strftime('%H:%M:%S')}] {msg}", flush=True)


async def varredura(ctx, cfg, estado: Estado, notif: Notificador) -> list[str]:
    """Uma passada por todas as lojas. Devolve linhas de relatório."""
    t0 = time.monotonic()
    sem = asyncio.Semaphore(PARALELO)
    lojas = [LOJAS[c] for c in cfg.lojas_ativas if c in LOJAS]
    resultados = await asyncio.gather(*(coletar_loja(ctx, l, sem) for l in lojas))

    relatorio: list[str] = []
    consoles = []
    for res in resultados:
        st = estado.loja(res.loja.codigo)
        ofertas = [para_oferta(res.loja, b) for b in res.brutos]
        ps5 = [
            o for o in ofertas
            if eh_console_ps5(o.titulo, cfg.aceitar_usados)
            and o.preco and o.preco >= cfg.preco_minimo_console
            and not o.indisponivel
        ]
        consoles.extend(ps5)
        st["ultimo_status"] = res.status
        st["itens_ultima"] = len(res.brutos)
        if res.status == "ok":
            st["ok_no_dia"] += 1
            st["ultimo_ok"] = iso(agora())
            if st["falhas_seguidas"] >= cfg.avisar_loja_com_falha_apos_varreduras:
                log(f"{res.loja.nome}: voltou a funcionar")
            st["falhas_seguidas"] = 0
            st["aviso_falha_enviado"] = False
        else:
            st["falhas_no_dia"] += 1
            st["falhas_seguidas"] += 1
            if st["falhas_seguidas"] >= cfg.avisar_loja_com_falha_apos_varreduras and not st["aviso_falha_enviado"]:
                if notif.avisar_falha_loja(res.loja.nome, res.status, res.detalhe, st["falhas_seguidas"]):
                    st["aviso_falha_enviado"] = True
        relatorio.append(
            f"{res.loja.nome:<15} {res.status:<10} cards={len(res.brutos):<3} PS5={len(ps5):<3}"
            + (f" | {res.detalhe}" if res.detalhe else "")
        )

    # 1) regras pelo card
    achados = []
    candidatos_pagina = []
    for o in consoles:
        o.regra = avaliar(o, cfg.regras)
        if o.regra:
            achados.append(o)
        elif o.preco < cfg.preco_teto:
            candidatos_pagina.append(o)

    # 2) PS5 abaixo do teto sem parcelamento suficiente no card: confere a página do produto
    #    (algumas lojas mostram mais parcelas só na página). Resultado fica em cache por 30 min.
    abrir = []
    for o in candidatos_pagina:
        c = estado.cache_pagina(o.chave)
        if c is not None:
            if c.get("n"):
                _aplicar_pagina(o, c)
        else:
            abrir.append(o)
    abrir = sorted(abrir, key=lambda o: o.preco)[: cfg.max_paginas_de_produto_por_varredura]
    if abrir:
        sem_pag = asyncio.Semaphore(3)
        res_pag = await asyncio.gather(*(checar_pagina_produto(ctx, o, sem_pag) for o in abrir))
        for o, (parc, erro) in zip(abrir, res_pag):
            if erro:
                continue  # tenta de novo na próxima varredura
            info = {"n": parc.n, "parcela": parc.parcela, "total": parc.total, "condicao": parc.condicao} if parc else {"n": 0}
            estado.guardar_pagina(o.chave, info)
            if parc:
                _aplicar_pagina(o, info)
    for o in candidatos_pagina:
        if o.fonte_parcelamento != "card":
            o.regra = avaliar(o, cfg.regras)
            if o.regra:
                achados.append(o)

    # 3) resumo do dia
    for o in consoles:
        estado.registrar_melhor(o.chave, {
            "loja": o.loja_nome, "titulo": o.titulo, "link": o.link,
            "total": o.total_parcelado or o.preco,
            "parc": o.parcelamento.descricao() if o.parcelamento else "sem parcelamento sem juros",
        })
    estado.dados["resumo"]["varreduras"] += 1

    # 4) alerta imediato
    novos = [o for o in achados if estado.precisa_alertar(o.chave, o.total_parcelado, o.parcelamento.n,
                                                          cfg.realertar_mesma_oferta_apos_horas)]
    if novos:
        for o in novos:
            log("OFERTA! " + o.resumo())
        if notif.alertar_ofertas(novos):
            for o in novos:
                estado.marcar_alertado(o.chave, o.total_parcelado, o.parcelamento.n)
        estado.salvar()

    dur = time.monotonic() - t0
    relatorio.append(f"PS5 lidos: {len(consoles)} | dentro das regras: {len(achados)} | e-mails novos: {len(novos)} | {dur:.0f}s")
    baratos = sorted(consoles, key=lambda o: o.total_parcelado or 9e9)[:6]
    if baratos:
        relatorio.append("Mais baratos agora:")
        relatorio += ["  " + o.resumo() for o in baratos]
    return relatorio


def _aplicar_pagina(o, info: dict) -> None:
    from .analise import Parcelamento

    novo = Parcelamento(info["n"], info.get("parcela"), info.get("total"), True, info.get("condicao", ""))
    atual = o.parcelamento
    if atual is None or not atual.sem_juros or novo.n > atual.n:
        o.parcelamento = novo
        o.fonte_parcelamento = "pagina do produto"


def talvez_resumo_diario(cfg, estado: Estado, notif: Notificador) -> None:
    hoje = agora().date().isoformat()
    if agora().hour >= cfg.resumo_diario_hora and estado.dados.get("ultimo_resumo_data") != hoje:
        nomes = {c: LOJAS[c].nome for c in cfg.lojas_ativas if c in LOJAS}
        if notif.resumo_diario(estado.dados, nomes, cfg.regras):
            estado.dados["ultimo_resumo_data"] = hoje
            estado.reiniciar_resumo()
            estado.salvar()


def escrever_resumo_github(linhas: list[str]) -> None:
    caminho = os.getenv("GITHUB_STEP_SUMMARY")
    if not caminho:
        return
    with open(caminho, "a", encoding="utf-8") as f:
        f.write(f"### Última varredura — {agora().strftime('%d/%m %H:%M')}\n```\n" + "\n".join(linhas) + "\n```\n")


async def executar(duracao_min: float, uma_vez: bool) -> int:
    cfg = config_mod.carregar()
    notif = Notificador(cfg)
    if not cfg.email_configurado():
        log("ATENÇÃO: e-mail não configurado — as ofertas só vão aparecer no log.")
    estado = Estado(cfg.arquivo_estado)
    regras = " | ".join(f"< {reais(r['preco_maximo'])} com {r['parcelas_minimas']}x+ sem juros" for r in cfg.regras)
    log(f"Regras: {regras} | lojas: {', '.join(cfg.lojas_ativas)}")

    inicio = time.monotonic()
    ultimo_relatorio: list[str] = []
    async with async_playwright() as pw:
        browser = await abrir_navegador(pw)
        log(f"Navegador: {browser.version}")
        ctx = await novo_contexto(browser)
        n = 0
        while True:
            n += 1
            t_var = time.monotonic()
            try:
                ultimo_relatorio = await varredura(ctx, cfg, estado, notif)
                log(f"Varredura {n}:\n  " + "\n  ".join(ultimo_relatorio))
            except Exception as e:  # nunca deixa o robô parar por um erro isolado
                log(f"Varredura {n} falhou: {type(e).__name__}: {e}")
                try:
                    await ctx.close()
                except Exception:
                    pass
                if not browser.is_connected():
                    browser = await abrir_navegador(pw)
                ctx = await novo_contexto(browser)
            estado.salvar()
            talvez_resumo_diario(cfg, estado, notif)
            if uma_vez:
                break
            if n % 6 == 0:  # renova o contexto de vez em quando (memória)
                await ctx.close()
                ctx = await novo_contexto(browser)
            espera = cfg.intervalo_entre_varreduras_min * 60 - (time.monotonic() - t_var)
            restante = duracao_min * 60 - (time.monotonic() - inicio)
            if restante < max(espera, 0) + 100:
                break
            await asyncio.sleep(max(espera, 5))
        await browser.close()
    escrever_resumo_github(ultimo_relatorio)
    estado.salvar()
    log("Fim desta execução.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Buscador de ofertas de PS5")
    ap.add_argument("--duracao-min", type=float, default=25)
    ap.add_argument("--uma-vez", action="store_true")
    ap.add_argument("--teste-email", action="store_true")
    a = ap.parse_args()
    if a.teste_email:
        cfg = config_mod.carregar()
        if not cfg.email_configurado():
            print("E-mail não configurado: crie os Secrets EMAIL_REMETENTE, EMAIL_SENHA_APP e EMAIL_DESTINO.")
            return 1
        return 0 if Notificador(cfg).teste() else 1
    return asyncio.run(executar(a.duracao_min, a.uma_vez))


if __name__ == "__main__":
    sys.exit(main())
