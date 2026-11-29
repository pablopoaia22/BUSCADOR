"""Lojas monitoradas.

Seletores conferidos nas páginas reais de cada loja em 29/11/2026.
Para várias opções de seletor, separe com "||" (usa a primeira que existir).
Se uma loja mudar o site, ajuste só o bloco dela aqui.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Loja:
    codigo: str
    nome: str
    urls: list[str]
    card: str
    titulo: str
    preco: str = ""
    parcelamento: str = ""
    link: str = ""
    id_attr: str = ""
    id_regex: str = ""
    link_modelo: str = ""  # ex.: https://www.amazon.com.br/dp/{id}
    preco_juntar: bool = False
    extras: dict = field(default_factory=dict)

    def seletores(self) -> dict:
        return {
            "card": self.card,
            "titulo": self.titulo,
            "preco": self.preco,
            "parcelamento": self.parcelamento,
            "link": self.link,
            "id_attr": self.id_attr,
            "preco_juntar": self.preco_juntar,
        }


ML_BASE = "https://lista.mercadolivre.com.br/playstation-5{pag}_PriceRange_1500-4000_NoIndex_True"

LOJAS: dict[str, Loja] = {
    "mercadolivre": Loja(
        codigo="mercadolivre",
        nome="Mercado Livre",
        urls=[ML_BASE.format(pag=""), ML_BASE.format(pag="_Desde_49"), ML_BASE.format(pag="_Desde_97")],
        card=".poly-card",
        titulo="a.poly-component__title||h3 a||h2 a",
        preco=".poly-price__current",
        parcelamento=".poly-price__installments",
        id_regex=r"(MLB-?\d{6,})",
    ),
    "amazon": Loja(
        codigo="amazon",
        nome="Amazon",
        urls=["https://www.amazon.com.br/s?k=console+playstation+5&rh=p_36%3A150000-400000"],
        card='div[data-component-type="s-search-result"][data-asin]',
        titulo="h2",
        preco=".a-price:not(.a-text-price) .a-offscreen",
        id_attr="data-asin",
        link_modelo="https://www.amazon.com.br/dp/{id}",
    ),
    "magalu": Loja(
        codigo="magalu",
        nome="Magazine Luiza",
        urls=["https://www.magazineluiza.com.br/busca/console+playstation+5/"],
        card='[data-testid="product-card-container"]',
        titulo='[data-testid="product-card-title"]',
        preco='[data-testid="product-card-price-final"]',
        parcelamento='[data-testid="product-card-price-installment"]',
        link='a[data-testid="product-card-link"]',
        id_regex=r"/p/([0-9a-z]{6,})",
    ),
    "casasbahia": Loja(
        codigo="casasbahia",
        nome="Casas Bahia",
        urls=["https://www.casasbahia.com.br/console-playstation-5/b"],
        card=".dsvia-product-card",
        titulo=".product-card__title",
        preco=".product-card__highlight-price",
        parcelamento=".product-card__installment-text||.product-card__installment-wrapper-fixed",
        link='a[data-testid="product-card-link-overlay"]',
        id_regex=r"/p/(\d{5,})",
    ),
    "pontofrio": Loja(
        codigo="pontofrio",
        nome="Pontofrio",
        urls=["https://www.pontofrio.com.br/console-playstation-5/b"],
        card=".dsvia-product-card",
        titulo=".product-card__title",
        preco=".product-card__highlight-price",
        parcelamento=".product-card__installment-text||.product-card__installment-wrapper-fixed",
        link='a[data-testid="product-card-link-overlay"]',
        id_regex=r"/p/(\d{5,})",
    ),
    "kabum": Loja(
        codigo="kabum",
        nome="KaBuM!",
        urls=["https://www.kabum.com.br/gamer/playstation/consoles-playstation/playstation-5"],
        card='a[href*="/produto/"]',
        titulo='span[class*="nameCard"]||span.text-ellipsis||h3||h2',
        preco="span.font-semibold",
        preco_juntar=True,
        id_regex=r"/produto/(\d+)",
    ),
    "americanas": Loja(
        codigo="americanas",
        nome="Americanas",
        urls=["https://www.americanas.com.br/s?q=console+playstation+5"],
        card='[class*="ProductCard_productCard"]',
        titulo='h3[class*="productName"]||h3',
        preco='p[class*="productPrice"]',
        parcelamento='span[class*="productInstallments"]||[class*="Installments"]',
        id_regex=r"-(\d{5,})/p",
    ),
    "carrefour": Loja(
        codigo="carrefour",
        nome="Carrefour",
        urls=["https://www.carrefour.com.br/busca/console%20playstation%205"],
        card='a[data-testid="search-product-card"]',
        titulo="h2||h3",
        id_regex=r"-(\d{5,})(?:/p)?/?$",
    ),
}


# Executado DENTRO da página (navegador). Devolve os cards em formato simples.
JS_EXTRAIR = r"""
(cfg) => {
  const limpa = s => (s || '').replace(/\s+/g, ' ').trim();
  const primeiro = (root, sel) => {
    if (!sel) return null;
    for (const s of sel.split('||')) {
      try { const e = root.querySelector(s.trim()); if (e) return e; } catch (err) {}
    }
    return null;
  };
  const saida = [];
  const vistos = new Set();
  for (const c of document.querySelectorAll(cfg.card)) {
    let preco = '';
    const pe = primeiro(c, cfg.preco);
    if (pe) {
      const fr = pe.querySelector('.andes-money-amount__fraction');
      if (fr) {
        const ce = pe.querySelector('.andes-money-amount__cents');
        preco = 'R$ ' + fr.textContent + (ce ? ',' + ce.textContent : '');
      } else if (cfg.preco_juntar) {
        preco = limpa([...c.querySelectorAll(cfg.preco)].map(e => e.textContent).join(' '));
      } else {
        preco = limpa(pe.textContent);
      }
    }
    const te = primeiro(c, cfg.titulo);
    const titulo = limpa(te ? (te.getAttribute('aria-label') || te.getAttribute('title') || te.textContent) : '');
    const pa = primeiro(c, cfg.parcelamento);
    const a = c.tagName === 'A' ? c : (primeiro(c, cfg.link) || c.querySelector('a[href]') || c.closest('a[href]'));
    const link = a ? a.href : '';
    const id = cfg.id_attr ? (c.getAttribute(cfg.id_attr) || '') : '';
    if (!titulo && !preco) continue;
    const chave = id || link || titulo;
    if (!chave || vistos.has(chave)) continue;
    vistos.add(chave);
    saida.push({
      titulo, link, id, preco,
      parcelamento: pa ? limpa(pa.textContent) : '',
      texto: limpa(c.innerText || c.textContent).slice(0, 900),
    });
  }
  return saida;
}
"""

PALAVRAS_BLOQUEIO = [
    "captcha",
    "robot check",
    "digite os caracteres",
    "nao e um robo",
    "não é um robô",
    "nao sou um robo",
    "access denied",
    "acesso negado",
    "unusual traffic",
    "verify you are human",
    "verifique se voce e humano",
    "attention required",
    "request blocked",
    "px-captcha",
    "cf-challenge",
    "too many requests",
]
