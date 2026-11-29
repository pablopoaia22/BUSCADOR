"""Testes com textos REAIS copiados das lojas em 29/11/2026."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from buscador.analise import (  # noqa: E402
    Oferta,
    avaliar,
    eh_console_ps5,
    extrair_parcelamentos,
    melhor_na_pagina,
    melhor_sem_juros,
    preco_avista_no_texto,
    primeiro_valor,
)

REGRAS = [
    {"preco_maximo": 4000, "parcelas_minimas": 15},
    {"preco_maximo": 3500, "parcelas_minimas": 12},
]


def melhor(txt, preco=None):
    return melhor_sem_juros(extrair_parcelamentos(txt, preco))


# ------------------------------------------------------------ parcelas ----

def test_mercado_livre_sem_juros():
    p = melhor("10x R$350 sem juros")
    assert (p.n, p.parcela, p.total, p.sem_juros) == (10, 350.0, 3500.0, True)


def test_mercado_livre_com_juros_nao_conta():
    assert melhor("12x R$349,75", 3638) is None


def test_mercado_livre_preco_diferente_no_parcelado():
    p = melhor("ou R$2.892 em 10x R$289,23 sem juros", 2603)
    assert p.n == 10 and abs(p.total - 2892.3) < 0.01


def test_amazon_card():
    txt = ("PlayStation 5 R$ 3.732,55 R$3.732 , 55 R$ 4.259,00 R$4.259,00 à vista no Pix e NuPay "
           "[Débito ou Limite Adicional] ou em até 12x de R$ 327,41 R$327,41 sem juros Entrega R$ 23,28")
    p = melhor(txt)
    assert p.n == 12 and p.parcela == 327.41 and p.sem_juros
    assert preco_avista_no_texto(txt) is not None


def test_amazon_pagina_produto_tabela():
    txt = " ".join(f"Em {n}x de R$ {3929/n:.2f}".replace(".", ",") + " sem juros R$ 3.929,00" for n in range(2, 13))
    txt += " Controle Sony 21x de R$ 20,00 sem juros"  # item recomendado: deve ser ignorado
    p = melhor_na_pagina(txt, 3732.55)
    assert p.n == 12 and abs(p.total - 3929) < 1


def test_magalu():
    p = melhor("Ou R$ 4.741,23 em 10x de R$ 474,12 sem jurosou R$ 4.741,23 em 10x de R$ 474,12 sem juros")
    assert p.n == 10 and abs(p.total - 4741.2) < 0.1


def test_casas_bahia():
    p = melhor("por R$ 419,00 ou em até 6x de R$ 69,83 sem juros ouR$ 419,00 ou em até 6x de R$ 69,83 sem juros ou")
    assert p.n == 6 and p.parcela == 69.83


def test_kabum_sem_texto_sem_juros_mas_soma_igual():
    p = melhor("R$ 4.649,07 R$ 4.299,00 Desconto: -7% No PIX ou 10x de R$ 429,90", 4299.00)
    assert p.n == 10 and p.sem_juros


def test_americanas():
    p = melhor("em 10x de R$ 474,12 sem juros no cartão de credito")
    assert p.n == 10 and p.condicao == "no cartao de credito"


def test_carrefour_20x_sem_valor_da_parcela():
    txt = ("Jogo Gran Theft Auto VI - GTA 6 PlayStation 5R$ 449,90à vista no Pixou R$ 449,90 em 20x sem juros "
           "nos Cartões Carrefour")
    p = melhor(txt)
    assert p.n == 20 and p.total == 449.90 and p.condicao == "nos cartoes carrefour"
    assert preco_avista_no_texto(txt) == 449.90


def test_carrefour_avista():
    txt = "R$ 7.199,99 à vista no Pix 10% OFF ou R$ 7.999,99 em 12x sem juros nos Cartões Carrefour"
    assert preco_avista_no_texto(txt) == 7199.99
    assert melhor(txt).total == 7999.99


def test_valores():
    assert primeiro_valor("Preço R$ 4.598,99R$ 4.598,99") == 4598.99
    assert primeiro_valor("R$ 3.500") == 3500.0
    assert primeiro_valor("R$1.153") == 1153.0


# -------------------------------------------------------- é console? ----

CONSOLES = [
    "Consola Sony Playstation 5 Slim Digital 1tb Ssd 4k 825gb Blanco",
    "Bundle Playstation Digital Con Astrobot + Gran Turismo 7 White",
    "Console Sony Playstation 5 Edição Slim Disk 1tb Branco",
    "Pacote de console PS5 Digital Battle Yellow de edição limitada",
    "Sony PlayStation 5 Slim 1TB cor branco",
    "Kit Console Playstation 5 Slim 1tb Com Leitor + Gta VI",
    "Junte Playstation Digital com Astrobot + Gran Turismo",
    "Ps5 Hw 2015 Standard Slim Console Sony",
    "Sony PlayStation 5 Edição Digital 825GB 1 Controle",
    "Console PlayStation®5 Slim Disk - Pacote ASTRO BOT",
    "Console Playstation 5 Pro Ssd 2Tb Branco",
    "Console Sony PlayStation 5, SSD 825GB, Controle Sem Fio DualSense + 2 Jogos Digitais, Edição Digital",
    "Console Playstation 5 Slim Edição Digital 825 Gb",
]

NAO_CONSOLES = [
    "Unidade De Disco Playstation 5 Slim Cor Branco",
    "Caixa Vazia Compatível Ps5 Para Colecionar E Presentear",
    "Cronos: The New Dawn - Playstation 5 Physical",
    "Console remoto Playstation Portal para Playstation 5",
    "Controle Dualsense Ps5 Gta 6 VI Edição Limitada Especial",
    "Controle Scuf Omega Playstation 5 Computador",
    "Playstation Vr2 Óculos De Realidade Virtual Vr Ps5 Branco",
    "Playstation Portal Para Console Ps5",
    "VR2 PlayStation™",
    "Playstation 5 DualSense Wireless Controller (KSA Version)",
    "Volante Thrustmaster T-248R - PS5, PS4 e PC",
    "Grand Theft Auto VI - Playstation 5",
    "Controle sem fio DualSense™ PlayStation 5 - Gray Camouflage",
    "Nintendo, Console + Jogo, Switch OLED Branco",
    "Console Xbox One X - 1TB - Preto",
    "Console Playstation 5 Slim Usado Com Nota",
]


def test_consoles_reconhecidos():
    for t in CONSOLES:
        assert eh_console_ps5(t), t


def test_acessorios_excluidos():
    for t in NAO_CONSOLES:
        assert not eh_console_ps5(t), t


# --------------------------------------------------------------- regras ----

def oferta(preco, txt):
    return Oferta("x", "X", "Console PS5", "https://x", "k", preco, melhor(txt, preco))


def test_regra_21x_abaixo_de_4000():
    assert avaliar(oferta(3700, "ou R$ 3.999,00 em 21x de R$ 190,43 sem juros"), REGRAS)["parcelas_minimas"] == 15


def test_regra_total_parcelado_acima_de_4000_nao_alerta():
    # à vista abaixo de 4 mil, mas o parcelado passa de 4 mil
    assert avaliar(oferta(3700, "ou R$ 4.199,00 em 21x de R$ 199,95 sem juros"), REGRAS) is None


def test_regra_12x_so_abaixo_de_3500():
    assert avaliar(oferta(3400, "12x de R$ 283,25 sem juros"), REGRAS)["parcelas_minimas"] == 12
    assert avaliar(oferta(3600, "12x de R$ 300,00 sem juros"), REGRAS) is None


def test_regra_10x_nao_alerta():
    assert avaliar(oferta(3000, "10x de R$ 300,00 sem juros"), REGRAS) is None


def test_regra_com_juros_nao_alerta():
    assert avaliar(oferta(3000, "21x de R$ 160,00"), REGRAS) is None
