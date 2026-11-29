"""Envio dos e-mails (alerta de oferta, aviso de loja com falha, resumo diário)."""
from __future__ import annotations

import html
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from .analise import Oferta, reais
from .config import Config
from .estado import agora


class Notificador:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    def enviar(self, assunto: str, texto: str, corpo_html: str, prioridade_alta: bool = False) -> bool:
        cfg = self.cfg
        if not cfg.email_configurado():
            print("!! E-mail NÃO configurado (EMAIL_REMETENTE / EMAIL_SENHA_APP / EMAIL_DESTINO). Assunto:", assunto)
            return False
        msg = EmailMessage()
        msg["Subject"] = assunto
        msg["From"] = formataddr(("Buscador PS5", cfg.email_remetente))
        msg["To"] = ", ".join(cfg.email_destino)
        msg["Message-ID"] = make_msgid(domain="buscador-ps5")
        if prioridade_alta:
            msg["X-Priority"] = "1"
            msg["Importance"] = "High"
        msg.set_content(texto)
        msg.add_alternative(corpo_html, subtype="html")
        for tentativa in range(3):
            try:
                if cfg.smtp_porta == 465:
                    with smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_porta, context=ssl.create_default_context(), timeout=30) as s:
                        s.login(cfg.email_remetente, cfg.email_senha)
                        s.send_message(msg)
                else:  # 587 (STARTTLS) ou servidor local de teste
                    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_porta, timeout=30) as s:
                        s.ehlo()
                        if s.has_extn("starttls"):
                            s.starttls(context=ssl.create_default_context())
                            s.ehlo()
                        if s.has_extn("auth"):
                            s.login(cfg.email_remetente, cfg.email_senha)
                        s.send_message(msg)
                print(f">> E-mail enviado: {assunto}")
                return True
            except smtplib.SMTPAuthenticationError as e:
                print("!! Gmail recusou o login. Confira EMAIL_REMETENTE e a SENHA DE APP (não é a senha normal).", e)
                return False
            except Exception as e:
                print(f"!! Falha ao enviar e-mail (tentativa {tentativa + 1}/3): {e}")
                time.sleep(4)
        return False

    # ------------------------------------------------------------ ofertas ----
    def alertar_ofertas(self, ofertas: list[Oferta]) -> bool:
        ofertas = sorted(ofertas, key=lambda o: (o.total_parcelado or 9e9))
        o = ofertas[0]
        p = o.parcelamento
        assunto = f"🚨 PS5 {reais(o.total_parcelado)} em {p.n}x sem juros — {o.loja_nome}"
        if len(ofertas) > 1:
            assunto += f" (+{len(ofertas) - 1} oferta{'s' if len(ofertas) > 2 else ''})"

        linhas_txt = []
        blocos = []
        for of in ofertas:
            pp = of.parcelamento
            regra = of.regra or {}
            linhas_txt.append(
                f"{of.loja_nome} — {of.titulo}\n"
                f"  Parcelado: {reais(of.total_parcelado)} em {pp.descricao()}\n"
                f"  À vista: {reais(of.preco)}\n"
                f"  Regra: abaixo de {reais(regra.get('preco_maximo'))} com {regra.get('parcelas_minimas')}x ou mais\n"
                f"  COMPRAR: {of.link}\n"
            )
            fonte = " (conferido na página do produto)" if of.fonte_parcelamento != "card" else ""
            blocos.append(f"""
<div style="border:2px solid #0070d1;border-radius:12px;padding:16px;margin:0 0 16px 0;font-family:Arial,sans-serif">
  <div style="font-size:13px;color:#555;text-transform:uppercase;letter-spacing:.5px">{html.escape(of.loja_nome)}</div>
  <div style="font-size:17px;font-weight:bold;margin:6px 0 10px 0;color:#111">{html.escape(of.titulo)}</div>
  <div style="font-size:26px;font-weight:bold;color:#0a7d2c">{reais(of.total_parcelado)}</div>
  <div style="font-size:16px;color:#111;margin:2px 0 4px 0">em <b>{html.escape(pp.descricao())}</b>{html.escape(fonte)}</div>
  <div style="font-size:14px;color:#555">À vista: {reais(of.preco)}</div>
  <a href="{html.escape(of.link, quote=True)}"
     style="display:inline-block;margin-top:14px;background:#0070d1;color:#fff;text-decoration:none;
            font-size:18px;font-weight:bold;padding:14px 26px;border-radius:8px">COMPRAR AGORA</a>
  <div style="font-size:11px;color:#888;margin-top:10px;word-break:break-all">{html.escape(of.link)}</div>
</div>""")

        momento = agora().strftime("%d/%m/%Y %H:%M")
        texto = f"Oferta de PS5 encontrada em {momento} (horário de Brasília).\n\n" + "\n".join(linhas_txt) + (
            "\nConfira o preço e o parcelamento no carrinho antes de pagar: lojas mudam o preço a qualquer momento."
        )
        corpo = f"""<html><body style="margin:0;padding:16px;background:#f4f6f8">
<div style="max-width:560px;margin:auto">
<div style="font-family:Arial,sans-serif;font-size:15px;color:#111;margin-bottom:12px">
  🎮 <b>Oferta de PS5 dentro das suas regras</b> — {momento}</div>
{''.join(blocos)}
<div style="font-family:Arial,sans-serif;font-size:12px;color:#666">
Confira o preço e o parcelamento no carrinho antes de pagar: as lojas mudam valores a qualquer momento
e algumas condições valem só para o cartão da própria loja.</div>
</div></body></html>"""
        return self.enviar(assunto, texto, corpo, prioridade_alta=True)

    # -------------------------------------------------------- loja falhou ----
    def avisar_falha_loja(self, nome: str, status: str, detalhe: str, falhas: int) -> bool:
        motivo = {
            "bloqueado": "a loja está bloqueando o robô (pediu captcha/verificação)",
            "sem_cards": "a página abriu, mas não apareceu nenhum produto (a loja pode ter mudado o site)",
        }.get(status, "erro ao abrir a página")
        assunto = f"⚠️ Buscador PS5: {nome} sem resposta há {falhas} varreduras"
        texto = (
            f"O buscador não está conseguindo ler a {nome}: {motivo}.\n"
            f"Detalhe técnico: {detalhe}\n\nAs outras lojas continuam sendo monitoradas. "
            "Você recebe outro aviso se esta loja voltar a falhar depois de se recuperar."
        )
        corpo = f"<html><body style='font-family:Arial,sans-serif'><p>{html.escape(texto).replace(chr(10), '<br>')}</p></body></html>"
        return self.enviar(assunto, texto, corpo)

    # ------------------------------------------------------------- resumo ----
    def resumo_diario(self, estado_dados: dict, nomes_lojas: dict[str, str], regras: list[dict]) -> bool:
        resumo = estado_dados["resumo"]
        lojas = estado_dados["lojas"]
        linhas = []
        for cod, nome in nomes_lojas.items():
            l = lojas.get(cod, {})
            ok, falhas = l.get("ok_no_dia", 0), l.get("falhas_no_dia", 0)
            situacao = "✅ funcionando" if ok and l.get("ultimo_status") == "ok" else (
                "⚠️ instável" if ok else "❌ sem leitura")
            linhas.append((nome, situacao, ok, falhas, l.get("ultimo_ok", "")[:16].replace("T", " ")))
        melhores = sorted(resumo.get("melhores", {}).values(), key=lambda m: m["total"])[:8]

        regras_txt = " ou ".join(f"abaixo de {reais(r['preco_maximo'])} com {r['parcelas_minimas']}x+ sem juros" for r in regras)
        txt = [f"Resumo do Buscador PS5 desde {resumo.get('desde', '')[:16].replace('T', ' ')}",
               f"Varreduras feitas: {resumo.get('varreduras', 0)}", f"Regras: {regras_txt}", "", "Lojas:"]
        txt += [f"- {n}: {s} (leituras ok: {o}, falhas: {f}, última leitura ok: {u or '—'})" for n, s, o, f, u in linhas]
        txt += ["", "PS5 mais baratos vistos (total no parcelado):"]
        txt += [f"- {m['loja']}: {reais(m['total'])} — {m['parc']} — {m['titulo'][:60]} — {m['link']}" for m in melhores] or ["- nenhum console lido"]

        tr_lojas = "".join(
            f"<tr><td style='padding:4px 8px'>{html.escape(n)}</td><td style='padding:4px 8px'>{s}</td>"
            f"<td style='padding:4px 8px;text-align:center'>{o}</td><td style='padding:4px 8px;text-align:center'>{f}</td>"
            f"<td style='padding:4px 8px'>{html.escape(u or '—')}</td></tr>"
            for n, s, o, f, u in linhas
        )
        tr_melhores = "".join(
            f"<tr><td style='padding:4px 8px'>{html.escape(m['loja'])}</td><td style='padding:4px 8px'><b>{reais(m['total'])}</b></td>"
            f"<td style='padding:4px 8px'>{html.escape(m['parc'])}</td>"
            f"<td style='padding:4px 8px'><a href='{html.escape(m['link'], quote=True)}'>{html.escape(m['titulo'][:60])}</a></td></tr>"
            for m in melhores
        ) or "<tr><td colspan='4' style='padding:4px 8px'>nenhum console lido</td></tr>"
        corpo = f"""<html><body style="font-family:Arial,sans-serif;font-size:14px;color:#111">
<h2 style="margin:0 0 6px 0">🎮 Buscador PS5 — resumo diário</h2>
<p style="margin:0 0 12px 0;color:#555">Desde {html.escape(resumo.get('desde', '')[:16].replace('T', ' '))} ·
{resumo.get('varreduras', 0)} varreduras · Regras: {html.escape(regras_txt)}</p>
<table style="border-collapse:collapse;border:1px solid #ddd"><tr style="background:#f0f0f0">
<th style="padding:4px 8px;text-align:left">Loja</th><th style="padding:4px 8px;text-align:left">Situação</th>
<th style="padding:4px 8px">Leituras ok</th><th style="padding:4px 8px">Falhas</th><th style="padding:4px 8px;text-align:left">Última leitura ok</th></tr>
{tr_lojas}</table>
<h3 style="margin:18px 0 6px 0">PS5 mais baratos vistos (total no parcelado)</h3>
<table style="border-collapse:collapse;border:1px solid #ddd"><tr style="background:#f0f0f0">
<th style="padding:4px 8px;text-align:left">Loja</th><th style="padding:4px 8px;text-align:left">Total</th>
<th style="padding:4px 8px;text-align:left">Parcelamento</th><th style="padding:4px 8px;text-align:left">Produto</th></tr>
{tr_melhores}</table>
<p style="color:#666;font-size:12px">Se aparecer uma oferta dentro das regras, você recebe um e-mail na hora (não espera este resumo).</p>
</body></html>"""
        return self.enviar("🎮 Buscador PS5 — resumo diário (robô ativo)", "\n".join(txt), corpo)

    def teste(self) -> bool:
        texto = ("Este é um e-mail de teste do Buscador PS5. Se você recebeu, o envio está funcionando "
                 "e os alertas de oferta vão chegar neste endereço.")
        corpo = f"<html><body style='font-family:Arial,sans-serif'><h2>✅ Buscador PS5 configurado</h2><p>{texto}</p></body></html>"
        return self.enviar("✅ Teste do Buscador PS5", texto, corpo)
