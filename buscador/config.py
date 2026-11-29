from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    regras: list[dict]
    lojas_ativas: list[str]
    preco_minimo_console: float = 1500
    aceitar_usados: bool = False
    intervalo_entre_varreduras_min: float = 3
    realertar_mesma_oferta_apos_horas: float = 6
    avisar_loja_com_falha_apos_varreduras: int = 8
    resumo_diario_hora: int = 8
    max_paginas_de_produto_por_varredura: int = 8
    # e-mail (vem dos Secrets do GitHub)
    smtp_host: str = "smtp.gmail.com"
    smtp_porta: int = 465
    email_remetente: str = ""
    email_senha: str = ""
    email_destino: list[str] = field(default_factory=list)
    arquivo_estado: Path = RAIZ / "estado" / "estado.json"

    @property
    def preco_teto(self) -> float:
        return max(r["preco_maximo"] for r in self.regras)

    def email_configurado(self) -> bool:
        return bool(self.email_remetente and self.email_senha and self.email_destino)


def carregar(caminho: Path | None = None) -> Config:
    dados = json.loads((caminho or RAIZ / "config.json").read_text(encoding="utf-8"))
    dados = {k: v for k, v in dados.items() if not k.startswith("_")}
    cfg = Config(**dados)
    cfg.smtp_host = os.getenv("SMTP_HOST", cfg.smtp_host) or cfg.smtp_host
    cfg.smtp_porta = int(os.getenv("SMTP_PORTA", cfg.smtp_porta) or cfg.smtp_porta)
    cfg.email_remetente = os.getenv("EMAIL_REMETENTE", "").strip()
    cfg.email_senha = os.getenv("EMAIL_SENHA_APP", "").replace(" ", "").strip()
    destino = os.getenv("EMAIL_DESTINO", "").strip() or cfg.email_remetente
    cfg.email_destino = [d.strip() for d in destino.replace(";", ",").split(",") if d.strip()]
    if os.getenv("ARQUIVO_ESTADO"):
        cfg.arquivo_estado = Path(os.environ["ARQUIVO_ESTADO"])
    for r in cfg.regras:
        r["preco_maximo"] = float(r["preco_maximo"])
        r["parcelas_minimas"] = int(r["parcelas_minimas"])
    return cfg
