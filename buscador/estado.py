"""Memória entre execuções (ofertas já avisadas, saúde de cada loja, resumo do dia).

No GitHub Actions a pasta estado/ é guardada no cache entre uma execução e outra.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

BRT = timezone(timedelta(hours=-3))


def agora() -> datetime:
    return datetime.now(BRT)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def de_iso(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


class Estado:
    def __init__(self, caminho: Path):
        self.caminho = caminho
        self.dados: dict = {
            "alertados": {},
            "lojas": {},
            "cache_pagina": {},
            "resumo": {"desde": iso(agora()), "varreduras": 0, "melhores": {}},
            "ultimo_resumo_data": "",
        }
        if caminho.exists():
            try:
                self.dados.update(json.loads(caminho.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                pass  # arquivo corrompido: começa do zero

    def salvar(self) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.caminho.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.caminho)

    # ---------------------------------------------------------- alertas ----
    def precisa_alertar(self, chave: str, total: float, n: int, realertar_h: float) -> bool:
        ant = self.dados["alertados"].get(chave)
        if not ant:
            return True
        if total <= ant["total"] - 20 or n > ant["n"]:
            return True  # ficou melhor
        quando = de_iso(ant["quando"])
        return quando is None or agora() - quando >= timedelta(hours=realertar_h)

    def marcar_alertado(self, chave: str, total: float, n: int) -> None:
        self.dados["alertados"][chave] = {"total": total, "n": n, "quando": iso(agora())}

    # ------------------------------------------------------------ lojas ----
    def loja(self, codigo: str) -> dict:
        return self.dados["lojas"].setdefault(
            codigo,
            {
                "falhas_seguidas": 0,
                "ultimo_ok": "",
                "ultimo_status": "",
                "aviso_falha_enviado": False,
                "ok_no_dia": 0,
                "falhas_no_dia": 0,
                "itens_ultima": 0,
            },
        )

    # ------------------------------------------------ cache de páginas ----
    def cache_pagina(self, chave: str, minutos: int = 30) -> dict | None:
        c = self.dados["cache_pagina"].get(chave)
        if not c:
            return None
        quando = de_iso(c.get("quando"))
        if quando is None or agora() - quando > timedelta(minutes=minutos):
            return None
        return c

    def guardar_pagina(self, chave: str, valor: dict) -> None:
        valor["quando"] = iso(agora())
        self.dados["cache_pagina"][chave] = valor
        # limpeza de entradas velhas
        limite = agora() - timedelta(hours=6)
        self.dados["cache_pagina"] = {
            k: v for k, v in self.dados["cache_pagina"].items() if (de_iso(v.get("quando")) or limite) > limite
        }

    # ----------------------------------------------------------- resumo ----
    def registrar_melhor(self, chave: str, info: dict) -> None:
        m = self.dados["resumo"]["melhores"]
        ant = m.get(chave)
        if not ant or info["total"] < ant["total"]:
            m[chave] = info
        if len(m) > 60:  # guarda só os mais baratos
            self.dados["resumo"]["melhores"] = dict(sorted(m.items(), key=lambda kv: kv[1]["total"])[:40])

    def reiniciar_resumo(self) -> None:
        self.dados["resumo"] = {"desde": iso(agora()), "varreduras": 0, "melhores": {}}
        for loja in self.dados["lojas"].values():
            loja["ok_no_dia"] = 0
            loja["falhas_no_dia"] = 0
