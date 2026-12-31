"""Gera o app do painel (PWA para iPhone/Android/PC) na pasta site/.

Roda no GitHub Actions às 8h, 12h e 19h (horário de Brasília) e publica no
GitHub Pages. Também pode rodar no PC para testar:

    python gerar_app.py                 (coleta os dados e gera site/)
    python gerar_app.py --sem-coletar   (usa dados/brasil.json como está)
    python gerar_app.py --arquivo estado/brasil.json
                                        (guarda os dados nesse arquivo; é o que o
                                         GitHub usa, separado do dados/ do PC)
    python gerar_app.py --avisar        (manda notificação ao celular pelo ntfy;
                                         tópico na variável de ambiente NTFY_TOPICO)
"""
import json
import os
import struct
import sys
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import agenda  # noqa: E402
import coletar  # noqa: E402
from rodar_diario import texto_alerta  # noqa: E402

SITE = BASE / "site"
BRT = timezone(timedelta(hours=-3))
VERSAO = datetime.now(BRT).strftime("%Y%m%d%H%M")

MANIFEST = {
    "name": "Painel Econômico – Brasil",
    "short_name": "Painel Econ.",
    "description": "Indicadores econômicos do Brasil desde 1994: PIB, inflação, juros, câmbio, bolsa, crédito, contas públicas e imóveis.",
    "lang": "pt-BR",
    "start_url": "./",
    "scope": "./",
    "display": "standalone",
    "background_color": "#f9f9f9",
    "theme_color": "#257de0",
    "icons": [
        {"src": "icones/icone-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "icones/icone-512.png", "sizes": "512x512", "type": "image/png"},
        {"src": "icones/icone-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}

# Rede primeiro (dados sempre frescos); sem internet, abre a última versão guardada.
SW = """const CACHE = 'painel-v1';
const ARQS = ['./', 'manifest.webmanifest', 'icones/icone-180.png', 'icones/icone-192.png'];
self.addEventListener('install', e => { self.skipWaiting(); e.waitUntil(caches.open(CACHE).then(c => c.addAll(ARQS))); });
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || !e.request.url.startsWith(self.location.origin)) return;
  e.respondWith(fetch(e.request, {cache: 'no-store'}).then(r => {
    if (r.ok) { const c = r.clone(); caches.open(CACHE).then(k => k.put(e.request, c)); }
    return r;
  }).catch(() => caches.match(e.request, {ignoreSearch: true})));
});
"""


# ------------------------------------------------------------------ ícone (PNG sem bibliotecas)
def png(caminho, n):
    """Fundo azul com quatro barras crescentes e uma linha de tendência."""
    azul, branco, laranja = (0x25, 0x7D, 0xE0), (0xFF, 0xFF, 0xFF), (0xF4, 0x72, 0x30)
    px = [[azul] * n for _ in range(n)]
    base, larg, esp = int(n * 0.78), int(n * 0.12), int(n * 0.05)
    x0 = int((n - (4 * larg + 3 * esp)) / 2)
    alturas = [0.22, 0.34, 0.30, 0.48]
    topos = []
    for i, h in enumerate(alturas):
        xa = x0 + i * (larg + esp)
        topo = base - int(n * h)
        topos.append((xa + larg // 2, topo - int(n * 0.07)))
        for y in range(topo, base):
            for x in range(xa, xa + larg):
                px[y][x] = branco
    grossura = max(2, n // 40)
    for (xa, ya), (xb, yb) in zip(topos, topos[1:]):
        passos = max(abs(xb - xa), abs(yb - ya)) * 2
        for k in range(passos + 1):
            x = xa + (xb - xa) * k / passos
            y = ya + (yb - ya) * k / passos
            for dy in range(-grossura, grossura + 1):
                for dx in range(-grossura, grossura + 1):
                    if dx * dx + dy * dy <= grossura * grossura:
                        px[int(y + dy)][int(x + dx)] = laranja
    bruto = b"".join(b"\x00" + bytes(c for p in linha for c in p) for linha in px)

    def bloco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)

    caminho.write_bytes(b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
                        + bloco(b"IDAT", zlib.compress(bruto, 9)) + bloco(b"IEND", b""))


# ------------------------------------------------------------------ montagem
# ------------------------------------------------------------------ avisos no celular (ntfy)
URL_APP = "https://ivilanova.github.io/painel-economico/"


def ja_enviado(topico, titulo):
    """Evita aviso repetido quando a rotina é disparada por mais de um agendador."""
    try:
        url = f"https://ntfy.sh/{topico}/json?poll=1&since=50m"
        with urllib.request.urlopen(urllib.request.Request(url, headers=coletar.UA), timeout=30) as r:
            return any(json.loads(l).get("title") == titulo for l in r.read().decode().splitlines() if l)
    except Exception:
        return False


def texto_mercado(m):
    """Tabela de mercado em texto, uma linha por índice (para o aviso das 8h)."""
    if not m or not m.get("linhas"):
        return ""
    nomes = {"dia": "dia", "mes": "mês", "ano": "ano"}
    pct = lambda v: "–" if v is None else (f"{v:+.2f}%" if abs(v) >= 0.005 else "0,00%").replace(".", ",")
    num = lambda v, d: f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    curto = {"Dólar (à vista)": "Dólar", "CDI (DI)": "CDI", "IPCA (inflação)": "IPCA"}
    linhas = ["MERCADO"]
    for l in m["linhas"]:
        atual = (num(l["atual"], 0) if l["un"] == "pts" else "R$ " + num(l["atual"], 4) if l["un"] == "R$"
                 else num(l["atual"], 2) + "%" + (" a.a." if l["un"] == "% a.a." else " 12m"))
        jan = " · ".join(f"{nomes.get(c, c)} {pct(l['v'].get(c))}" for c in m["colunas"] if l["v"].get(c) is not None)
        linhas.append(f"• {curto.get(l['nome'], l['nome'])} {atual} ({l['data']}): {jan}")
    return "\n".join(linhas)


def avisar(eventos, novidades):
    """De manhã: resumo do dia. Nas demais rodadas: só se saiu dado novo."""
    topico = os.environ.get("NTFY_TOPICO")
    if not topico:
        print("  aviso não enviado: NTFY_TOPICO não definido")
        return
    manha = datetime.now(BRT).hour < 10
    if manha:
        texto = texto_alerta(eventos, novidades)
        if texto.startswith("Nenhuma divulgação"):
            texto = ""
        try:
            dados_arq = json.loads(coletar.ARQ.read_text(encoding="utf-8"))
            texto = (texto + "\n\n" if texto else "") + "Salário mínimo: " + coletar.texto_salario(dados_arq["series"])
            mercado = texto_mercado(dados_arq.get("mercado"))
            if mercado:
                texto = mercado + "\n\n" + texto
        except Exception as e:
            print("  mercado/salário fora do aviso:", e)
        if not texto:
            return
        titulo, prioridade, tags = "Painel Econômico – agenda do dia", 3, ["calendar"]
    else:
        if not novidades:
            return
        texto = texto_alerta([], novidades)
        titulo, prioridade, tags = "Saiu dado novo: " + ", ".join(n["nome"] for n in novidades)[:120], 4, ["chart_with_upwards_trend"]
    if ja_enviado(topico, titulo):
        print("  aviso já enviado há pouco; não repete")
        return
    corpo = json.dumps({"topic": topico, "title": titulo, "message": texto[:3900], "priority": prioridade,
                        "tags": tags, "click": URL_APP}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request("https://ntfy.sh/", data=corpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("  aviso enviado:", r.status, titulo)


def main():
    args = sys.argv[1:]
    if "--arquivo" in args:
        coletar.ARQ = BASE / args[args.index("--arquivo") + 1]
    novas = []
    if "--sem-coletar" in args:
        dados = json.loads(coletar.ARQ.read_text(encoding="utf-8"))
    else:
        antes = coletar.ARQ.read_text(encoding="utf-8") if coletar.ARQ.exists() else None
        print("Coletando séries...")
        dados, novas = coletar.coletar()
        # se nada mudou além do horário, mantém o arquivo antigo (evita commits inúteis)
        if antes:
            velho = json.loads(antes)
            if {k: v for k, v in velho.items() if k != "atualizado"} == {k: v for k, v in dados.items() if k != "atualizado"}:
                coletar.ARQ.write_text(antes, encoding="utf-8")
    print("Montando agenda...")
    eventos = agenda.montar()
    hoje = datetime.now(BRT).strftime("%Y-%m-%d")
    novidades = [n for n in dados.get("historico_novidades", []) if n.get("detectado", "").startswith(hoje)]

    tpl = (BASE / "template.html").read_text(encoding="utf-8")
    js = (BASE / "lib" / "echarts.min.js").read_text(encoding="utf-8")
    html = (tpl.replace("/*ECHARTS*/", js)
               .replace("/*DADOS*/", json.dumps(dados, ensure_ascii=False))
               .replace("/*AGENDA*/", json.dumps(eventos, ensure_ascii=False))
               .replace("/*NOVIDADES*/", json.dumps(novidades, ensure_ascii=False)))

    (SITE / "icones").mkdir(parents=True, exist_ok=True)
    (SITE / "index.html").write_text(html, encoding="utf-8")
    (SITE / "dados.json").write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    (SITE / "manifest.webmanifest").write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=1), encoding="utf-8")
    (SITE / "sw.js").write_text(SW.replace("painel-v1", "painel-" + VERSAO), encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    for n in (180, 192, 512):
        png(SITE / "icones" / f"icone-{n}.png", n)
    if "--avisar" in args:
        try:
            avisar(eventos, novas)
        except Exception as e:
            print("  falha ao avisar:", e)
    print(f"App gerado em {SITE} ({len(html) // 1024} KB) · {len(novidades)} novidade(s) hoje")


if __name__ == "__main__":
    main()
