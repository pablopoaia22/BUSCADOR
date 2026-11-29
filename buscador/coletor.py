"""Abre as lojas num Chrome real (sem janela) e lê os cards de produto."""
from __future__ import annotations

import asyncio
import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

from playwright.async_api import Browser, BrowserContext, Page
from playwright.async_api import TimeoutError as PWTimeout

from .analise import (
    Oferta,
    extrair_parcelamentos,
    melhor_na_pagina,
    melhor_sem_juros,
    normalizar,
    preco_avista_no_texto,
    primeiro_valor,
    RE_INDISPONIVEL,
)
from .lojas import JS_EXTRAIR, PALAVRAS_BLOQUEIO, Loja

STEALTH = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['pt-BR', 'pt', 'en-US', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
window.chrome = window.chrome || {runtime: {}};
"""

TIMEOUT_PAGINA_MS = 45_000
TIMEOUT_CARDS_MS = 25_000


@dataclass
class ResultadoLoja:
    loja: Loja
    status: str = "ok"  # ok | bloqueado | sem_cards | erro
    detalhe: str = ""
    brutos: list[dict] = field(default_factory=list)
    paginas_ok: int = 0


async def abrir_navegador(pw) -> Browser:
    args = ["--disable-blink-features=AutomationControlled", "--no-sandbox", "--disable-dev-shm-usage"]
    try:
        return await pw.chromium.launch(channel="chrome", headless=True, args=args)
    except Exception:  # Chrome não instalado: usa o Chromium do Playwright
        return await pw.chromium.launch(headless=True, args=args)


async def novo_contexto(browser: Browser) -> BrowserContext:
    major = (browser.version or "131").split(".")[0]
    ua = f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
    ctx = await browser.new_context(
        user_agent=ua,
        locale="pt-BR",
        timezone_id="America/Sao_Paulo",
        viewport={"width": 1366, "height": 900},
        extra_http_headers={"Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.7,en;q=0.6"},
    )
    await ctx.add_init_script(STEALTH)

    async def leve(route):
        if route.request.resource_type in ("image", "media", "font"):
            await route.abort()
        else:
            await route.continue_()

    await ctx.route("**/*", leve)
    return ctx


async def _rolar(page: Page) -> None:
    for _ in range(10):
        await page.mouse.wheel(0, 900)
        await page.wait_for_timeout(350)


async def _parece_bloqueio(page: Page) -> bool:
    try:
        html = normalizar(await page.content())
    except Exception:
        return False
    return any(normalizar(p) in html for p in PALAVRAS_BLOQUEIO)


async def coletar_loja(ctx: BrowserContext, loja: Loja, sem: asyncio.Semaphore) -> ResultadoLoja:
    res = ResultadoLoja(loja)
    problemas: list[str] = []
    for url in loja.urls:
        async with sem:
            page = await ctx.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_PAGINA_MS)
                try:
                    # aguarda os cards (também passa pelo desafio JS do Mercado Livre)
                    await page.wait_for_selector(loja.card, state="attached", timeout=TIMEOUT_CARDS_MS)
                except PWTimeout:
                    problemas.append("bloqueado" if await _parece_bloqueio(page) else "sem_cards")
                    continue
                await _rolar(page)
                brutos = await page.evaluate(JS_EXTRAIR, loja.seletores())
                res.brutos.extend(brutos)
                res.paginas_ok += 1
            except Exception as e:  # rede, timeout, navegador
                problemas.append(f"erro: {type(e).__name__}: {str(e)[:120]}")
            finally:
                await page.close()
    if res.paginas_ok == 0:
        res.status = "bloqueado" if "bloqueado" in problemas else ("sem_cards" if "sem_cards" in problemas else "erro")
        res.detalhe = "; ".join(problemas)[:300]
    elif problemas:
        res.detalhe = f"{len(problemas)} página(s) falharam: " + "; ".join(problemas)[:200]
    return res


# ----------------------------------------------------- bruto -> Oferta ----

def _limpar_link(link: str) -> str:
    try:
        p = urlsplit(link)
    except ValueError:
        return link
    rastreio = p.netloc.startswith("click") or "/sspa/" in p.path or "mclics" in p.netloc
    if rastreio:
        return link
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def para_oferta(loja: Loja, b: dict) -> Oferta:
    titulo = b.get("titulo") or ""
    texto = b.get("texto") or ""
    preco = primeiro_valor(b.get("preco")) or preco_avista_no_texto(texto) or primeiro_valor(texto)
    fonte_parc = b.get("parcelamento") or texto
    parc = melhor_sem_juros(extrair_parcelamentos(fonte_parc, preco))
    if parc is None and b.get("parcelamento"):
        parc = melhor_sem_juros(extrair_parcelamentos(texto, preco))

    ident = b.get("id") or ""
    link = b.get("link") or ""
    if loja.link_modelo and ident:
        link = loja.link_modelo.format(id=ident)
    link = _limpar_link(link)
    if not ident and loja.id_regex:
        m = re.search(loja.id_regex, link, re.I)
        ident = m.group(1).upper().replace("-", "") if m else ""
    if not ident:
        ident = hashlib.sha1((urlsplit(link).path or titulo).encode()).hexdigest()[:12]

    return Oferta(
        loja=loja.codigo,
        loja_nome=loja.nome,
        titulo=titulo,
        link=link,
        chave=f"{loja.codigo}:{ident}",
        preco=preco,
        parcelamento=parc,
        texto=texto,
        indisponivel=bool(RE_INDISPONIVEL.search(normalizar(texto))),
    )


async def checar_pagina_produto(ctx: BrowserContext, oferta: Oferta, sem: asyncio.Semaphore):
    """Abre a página do produto e procura o maior parcelamento sem juros."""
    async with sem:
        page = await ctx.new_page()
        try:
            await page.goto(oferta.link, wait_until="domcontentloaded", timeout=TIMEOUT_PAGINA_MS)
            await page.wait_for_timeout(3500)
            texto = await page.evaluate("document.body ? document.body.innerText : ''")
            return melhor_na_pagina(texto, oferta.preco), None
        except Exception as e:
            return None, f"{type(e).__name__}: {str(e)[:100]}"
        finally:
            await page.close()
