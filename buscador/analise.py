"""Leitura de preço e parcelamento e identificação de console PS5.

Tudo aqui trabalha sobre o TEXTO que as lojas mostram nos cards/páginas
(exemplos reais coletados em 29/11/2026 estão em tests/test_analise.py).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------- texto ----


def normalizar(txt: str | None) -> str:
    """Minúsculas, sem acentos, sem ®/™ e com espaços simples."""
    txt = (txt or "").replace(" ", " ")
    txt = re.sub(r"[®™©]", " ", txt)
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(c for c in txt if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", txt).strip().lower()


# valor em reais: "4.299,00", "350", "1.153", "3.732 , 55"
_VALOR = r"(\d{1,3}(?:\.\d{3})+|\d+)(?:\s*,\s*(\d{1,2}))?"
RE_DINHEIRO = re.compile(r"r\$\s*" + _VALOR)


def valor_br(inteiro: str, centavos: str | None) -> float:
    v = float(inteiro.replace(".", ""))
    if centavos:
        v += int(centavos.ljust(2, "0")) / 100
    return round(v, 2)


def primeiro_valor(txt: str | None) -> float | None:
    m = RE_DINHEIRO.search(normalizar(txt))
    return valor_br(m.group(1), m.group(2)) if m else None


RE_PRECO_AVISTA = re.compile(
    r"r\$\s*" + _VALOR + r"(?:(?!r\$).){0,28}?(?:a vista|no pix|pix\b)"
)


def preco_avista_no_texto(txt: str | None) -> float | None:
    """Fallback: valor que aparece logo antes de 'à vista' / 'no Pix'."""
    m = RE_PRECO_AVISTA.search(normalizar(txt))
    return valor_br(m.group(1), m.group(2)) if m else None


# ---------------------------------------------------------- parcelamento ----

RE_PARCELA = re.compile(
    r"(?:(?:ou|por)\s+r\$\s*(?P<tot>\d{1,3}(?:\.\d{3})+|\d+)(?:\s*,\s*(?P<totc>\d{1,2}))?\s+(?:ou\s+)?)?"
    r"(?:(?:em|ou)\s+)?(?:ate\s+)?"
    r"(?P<n>\d{1,2})\s*x\s*"
    r"(?:de\s+)?(?:r\$\s*(?P<par>\d{1,3}(?:\.\d{3})+|\d+)(?:\s*,\s*(?P<parc>\d{1,2}))?)?"
)
RE_PROXIMA_PARCELA = re.compile(r"\d{1,2}\s*x\b")
RE_SEM_JUROS = re.compile(r"sem juros|s/\s*juros|sem acrescimo|juros zero|0% de juros")
RE_COM_JUROS = re.compile(r"com juros|c/\s*juros")
RE_CONDICAO = re.compile(
    r"(?:sem juros|s/\s*juros|sem acrescimo)\s*((?:no|nos|na|nas|com|pelo|via)\s+[a-z0-9 ]{3,32}?)(?=\s*(?:ou\b|r\$|\d|$|[.,;|]))"
)


@dataclass
class Parcelamento:
    n: int
    parcela: float | None
    total: float | None  # total pago no parcelado
    sem_juros: bool
    condicao: str = ""
    trecho: str = ""

    def descricao(self) -> str:
        s = f"{self.n}x"
        if self.parcela:
            s += f" de {reais(self.parcela)}"
        s += " sem juros" if self.sem_juros else ""
        if self.condicao:
            s += " " + _acentuar(self.condicao)
        return s


_ACENTOS = {"cartoes": "cartões", "cartao": "cartão", "credito": "crédito", "debito": "débito"}


def _acentuar(txt: str) -> str:
    return " ".join(_ACENTOS.get(p, p) for p in txt.split())


def reais(v: float | None) -> str:
    if v is None:
        return "—"
    s = f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {s}"


def extrair_parcelamentos(txt: str | None, preco_avista: float | None = None) -> list[Parcelamento]:
    t = normalizar(txt)
    saida: list[Parcelamento] = []
    for m in RE_PARCELA.finditer(t):
        n = int(m.group("n"))
        if n < 2 or n > 36:
            continue
        parcela = valor_br(m.group("par"), m.group("parc")) if m.group("par") else None
        total_txt = valor_br(m.group("tot"), m.group("totc")) if m.group("tot") else None
        if parcela is None and total_txt is None:
            # "em até 21x sem juros" sem valor: só vale se vier "sem juros" logo em seguida
            pass
        # trecho seguinte, cortado na próxima oferta "Nx"
        resto = t[m.end(): m.end() + 60]
        prox = RE_PROXIMA_PARCELA.search(resto)
        if prox:
            resto = resto[: prox.start()]
        sem_juros = bool(RE_SEM_JUROS.search(resto)) and not RE_COM_JUROS.search(resto[:25])
        if parcela is not None:
            total = round(n * parcela, 2)
        else:
            total = total_txt
        if not sem_juros and parcela and preco_avista and total <= preco_avista * 1.005:
            # parcelado que soma o mesmo valor do preço à vista = sem juros (ex.: KaBuM)
            sem_juros = True
        if parcela is None and total is None and not sem_juros:
            continue
        cond = ""
        mc = RE_CONDICAO.search(resto)
        if mc:
            cond = mc.group(1).strip()
        saida.append(Parcelamento(n, parcela, total, sem_juros, cond, t[m.start(): m.end() + len(resto)].strip()))
    return saida


def melhor_sem_juros(parcs: list[Parcelamento]) -> Parcelamento | None:
    validos = [p for p in parcs if p.sem_juros]
    if not validos:
        return None
    return max(validos, key=lambda p: (p.n, -(p.total or 0)))


def melhor_na_pagina(txt: str, preco_ref: float) -> Parcelamento | None:
    """Página do produto: pega o maior nº de parcelas sem juros cujo total
    seja coerente com o preço do item (evita pegar parcelas de produtos
    recomendados na mesma página)."""
    ok = [
        p
        for p in extrair_parcelamentos(txt, preco_ref)
        if p.sem_juros and p.total and 0.95 * preco_ref <= p.total <= 1.35 * preco_ref
    ]
    return max(ok, key=lambda p: (p.n, -(p.total or 0))) if ok else None


# ----------------------------------------------------------- é um PS5? ----

RE_PS5 = re.compile(r"\b(?:ps ?5|playstation ?5|playstation (?:slim|pro|digital))\b")

# O PS5 tem que ser o ASSUNTO do título. Antes da 1ª menção a "PS5/PlayStation 5" só podem vir
# estas palavras ("Console Sony PlayStation 5…", "Kit Console PS5…", "Sony PlayStation 5…").
# Em jogos e acessórios o PS5 aparece no fim ("… - PlayStation 5", "… para PS5", "… for PS5").
PREFIXO_PERMITIDO = {
    "console", "consola", "consoles", "video", "videogame", "game", "sony", "kit", "combo", "pacote",
    "bundle", "junte", "novo", "nova", "lancamento", "oferta", "promocao", "black", "friday", "de", "do",
    "da", "com", "o", "a", "um", "1", "original", "lacrado", "lacrada", "oficial", "nacional",
}
RE_EXCLUI_SEMPRE = re.compile(
    r"\b(?:vr ?2|psvr|realidade virtual|portal|remoto|remote|caixa vazia|somente (?:a )?caixa|"
    r"sem (?:o )?console|nao acompanha|defeito|retirada de pecas|leia a descricao|replica|similar|"
    r"expansao|expansion|armazenamento|storage|upgrade|capa|skin|adesivo|pelicula|suporte|cooler|"
    r"ventoinha|carregador|carregamento|faceplate|tampa|steelbook|collector|colecionador|limited run|"
    r"trilogy|soundtrack|amiibo|gift ?card|cartao presente|assinatura|ps plus|playstation plus|"
    r"controller|joystick|gamepad|headset|volante|camera|unidade de disco|leitor de disco)\b"
)
RE_USADO = re.compile(r"\b(?:usado|usada|seminovo|semi novo|semi-novo|recondicionado|vitrine|open box|mostruario)\b")
RE_INDISPONIVEL = re.compile(r"indisponivel|esgotado|avise-me|avise me|sem estoque")
RE_PALAVRA_CONSOLE = re.compile(r"\b(?:console|consola|video ?game)\b")
RE_ARMAZENAMENTO = re.compile(r"\b(?:825 ?gb|1 ?tb|2 ?tb)\b")
RE_MODELO = re.compile(r"\b(?:slim|pro|digital|standard|disk|disco|midia fisica|com leitor|cfi[- ]?\d{3,}\w*)\b")
# palavras de acessório/jogo: só aceitas se o título também tiver "console" ou o armazenamento
# (ex.: "Console PS5 … + Controle + 2 Jogos" é console; "PS5 Controle Edge" não é)
RE_ACESSORIO_PALAVRA = re.compile(r"\b(?:dualsense|controles?|jogos?|games?|fone|cabo|bolsa|case|mochila|edition|edicao)\b")
SO_ENFEITE = {"branco", "branca", "preto", "preta", "cor", "white", "black", "novo", "nova", "original",
              "lacrado", "lacrada", "nacional", "sony", "br", "modelo", "2024", "2025", "2026"}


def eh_console_ps5(titulo: str, aceitar_usados: bool = False) -> bool:
    t = normalizar(titulo)
    m = RE_PS5.search(t)
    if not m:
        return False
    if any(p not in PREFIXO_PERMITIDO for p in re.findall(r"[a-z0-9]+", t[: m.start()])):
        return False  # tem outra coisa antes do "PS5": é jogo/acessório "para PS5"
    if RE_EXCLUI_SEMPRE.search(t):
        return False
    if not aceitar_usados and RE_USADO.search(t):
        return False
    tem_console = bool(RE_PALAVRA_CONSOLE.search(t))
    tem_armaz = bool(RE_ARMAZENAMENTO.search(t))
    if RE_ACESSORIO_PALAVRA.search(t) and not (tem_console or tem_armaz):
        # "edição digital" é modelo de console, não jogo
        sem_modelo = re.sub(r"\bedicao digital\b|\bdigital edition\b", " ", t)
        if RE_ACESSORIO_PALAVRA.search(sem_modelo):
            return False
    if tem_console or tem_armaz or RE_MODELO.search(t):
        return True
    resto = set(re.findall(r"[a-z0-9]+", t[m.end():]))
    return resto <= SO_ENFEITE  # "Sony PlayStation 5" puro


# --------------------------------------------------------------- oferta ----


@dataclass
class Oferta:
    loja: str
    loja_nome: str
    titulo: str
    link: str
    chave: str
    preco: float | None
    parcelamento: Parcelamento | None
    texto: str = ""
    indisponivel: bool = False
    fonte_parcelamento: str = "card"  # card | pagina do produto
    regra: dict | None = field(default=None)

    @property
    def total_parcelado(self) -> float | None:
        if self.parcelamento and self.parcelamento.total:
            return self.parcelamento.total
        return self.preco

    def resumo(self) -> str:
        p = self.parcelamento.descricao() if self.parcelamento else "sem parcelamento sem juros no card"
        return f"{self.loja_nome}: {self.titulo[:70]} | à vista {reais(self.preco)} | parcelado {reais(self.total_parcelado)} | {p}"


def avaliar(oferta: Oferta, regras: list[dict]) -> dict | None:
    """Retorna a regra atendida (a de maior exigência de parcelas primeiro)."""
    p = oferta.parcelamento
    if not p or not p.sem_juros or oferta.indisponivel:
        return None
    total = oferta.total_parcelado
    if total is None:
        return None
    for r in sorted(regras, key=lambda r: -r["parcelas_minimas"]):
        if p.n >= r["parcelas_minimas"] and total < r["preco_maximo"]:
            return r
    return None
