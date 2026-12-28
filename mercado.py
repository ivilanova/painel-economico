"""Aviso de mercado de hora em hora (10h às 18h, dias úteis): Ibovespa e dólar agora.

Roda no GitHub Actions e manda a notificação pelo ntfy (tópico em NTFY_TOPICO).
Fonte: Yahoo Finance (Ibovespa com atraso de ~15 min).

    python mercado.py           (mostra o texto, sem enviar)
    python mercado.py --enviar  (envia ao celular)
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
UA = {"User-Agent": "Mozilla/5.0 (painel-economico)"}
URL_APP = "https://ivilanova.github.io/painel-economico/"


def cotacao(ticker):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1d&interval=5m"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        m = json.loads(r.read())["chart"]["result"][0]["meta"]
    preco = m["regularMarketPrice"]
    anterior = m.get("previousClose") or m["chartPreviousClose"]
    quando = datetime.fromtimestamp(m["regularMarketTime"], BRT)
    return preco, (preco / anterior - 1) * 100, quando


def br(v, d):
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def seta(p):
    return ("▲ +" if p > 0 else "▼ " if p < 0 else "= ") + br(p, 2) + "%"


def montar():
    agora = datetime.now(BRT)
    ibov, p_ibov, t_ibov = cotacao("%5EBVSP")
    dolar, p_dolar, _ = cotacao("BRL%3DX")
    if t_ibov.date() != agora.date():
        if agora.hour >= 11:
            return None, None  # sem negócios na B3 hoje (feriado): não avisa
        linha_ibov = "Ibovespa: ainda sem negócios hoje"
    else:
        linha_ibov = f"Ibovespa {seta(p_ibov)}  ({br(ibov, 0)} pts, {t_ibov:%H:%M})"
    linha_dolar = f"Dólar {seta(p_dolar)}  (R$ {br(dolar, 4)})"
    titulo = f"{agora:%H}h · Ibov {seta(p_ibov) if t_ibov.date() == agora.date() else '–'} · Dólar {seta(p_dolar)}"
    return titulo, linha_ibov + "\n" + linha_dolar + "\nVariação sobre o fechamento anterior."


def ja_enviado(topico, hora):
    """Evita aviso repetido quando a rotina é disparada mais de uma vez na mesma hora."""
    try:
        url = f"https://ntfy.sh/{topico}/json?poll=1&since=50m"
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return any(json.loads(l).get("title", "").startswith(hora + " ·") for l in r.read().decode().splitlines() if l)
    except Exception:
        return False


def main():
    titulo, texto = montar()
    if not titulo:
        print("B3 sem negócios hoje; nada a enviar.")
        return
    print(titulo, "\n" + texto)
    if "--enviar" in sys.argv:
        topico = os.environ["NTFY_TOPICO"]
        if ja_enviado(topico, titulo.split(" ·")[0]):
            print("aviso desta hora já enviado; nada a fazer.")
            return
        corpo = json.dumps({"topic": topico, "title": titulo, "message": texto, "priority": 3,
                            "tags": ["money_with_wings"], "click": URL_APP}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request("https://ntfy.sh/", data=corpo, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            print("enviado:", r.status)


if __name__ == "__main__":
    main()
