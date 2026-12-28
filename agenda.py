"""Agenda de divulgações econômicas do Brasil.

- IBGE: calendário oficial (API servicodados.ibge.gov.br) -> datas exatas.
- Copom: calendário oficial do BCB (lista abaixo; atualizar 1x por ano).
- BCB (crédito, setor externo, fiscal, IBC-Br), FGV (IGP-M) e FipeZap não
  têm API de calendário -> datas ESTIMADAS pelo padrão histórico (marcadas "~").
"""
import json
import urllib.request
from datetime import date, datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0 (painel-economico)"}

# Dia da decisão (2º dia da reunião). Fonte: comunicados BCB.
# 2027: Comunicado nº 45.452 de 23/06/2026. Dez/2027 ainda a confirmar.
COPOM = ["2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-16",
         "2027-08-04", "2027-09-22", "2027-10-27", "2027-12-08"]

IBGE_PRODUTOS = {
    "Índice Nacional de Preços ao Consumidor Amplo": "IPCA",
    "Índice Nacional de Preços ao Consumidor Amplo 15": "IPCA-15 (prévia da inflação)",
    "Sistema de Contas Nacionais Trimestrais": "PIB trimestral (C+I+G, X, M)",
    "Divulgação mensal#pnadc1": "Desemprego (PNAD Contínua)",
    "PIM-PF Brasil#pimpf1": "Produção industrial",
    "Pesquisa Mensal de Comércio": "Vendas no varejo (PMC)",
    "Pesquisa Mensal de Serviços": "Volume de serviços (PMS)",
}


def pascoa(a):
    g, c = a % 19, a // 100
    h = (c - c // 4 - (8 * c + 13) // 25 + 19 * g + 15) % 30
    i = h - (h // 28) * (1 - (h // 28) * (29 // (h + 1)) * ((21 - g) // 11))
    j = (a + a // 4 + i + 2 - c + c // 4) % 7
    m = 3 + (i - j + 40) // 44
    return date(a, m, i - j + 28 - 31 * (m // 4))


def feriados(a):
    p = pascoa(a)
    fixos = ["01-01", "04-21", "05-01", "09-07", "10-12", "11-02", "11-15", "11-20", "12-25"]
    return {date.fromisoformat(f"{a}-{f}") for f in fixos} | {
        p - timedelta(days=48), p - timedelta(days=47), p - timedelta(days=2), p + timedelta(days=60)}


def dias_uteis_mes(a, m):
    d = date(a, m, 1)
    out = []
    fer = feriados(a)
    while d.month == m:
        if d.weekday() < 5 and d not in fer:
            out.append(d)
        d += timedelta(days=1)
    return out


def ibge(hoje, ate):
    url = (f"https://servicodados.ibge.gov.br/api/v3/calendario/?de={hoje:%m-%d-%Y}"
           f"&ate={ate:%m-%d-%Y}&qtd=500")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        itens = json.loads(r.read())["items"]
    out = []
    for it in itens:
        nome = IBGE_PRODUTOS.get(it["nome_produto"].strip())
        if not nome:
            continue
        d = datetime.strptime(it["data_divulgacao"][:10], "%d/%m/%Y").date()
        out.append({"data": d.isoformat(), "evento": nome, "fonte": "IBGE", "estimada": False,
                    "hora": it["data_divulgacao"][11:16]})
    return out


def estimadas(hoje, ate):
    out = []
    a, m = hoje.year, hoje.month
    for _ in range(3):
        du = dias_uteis_mes(a, m)
        def add(d, ev, fonte):
            if hoje <= d <= ate:
                out.append({"data": d.isoformat(), "evento": ev, "fonte": fonte, "estimada": True})
        add(du[-2], "IGP-M (mês corrente)", "FGV")
        add(du[min(len(du) - 1, 18)], "Crédito, inadimplência e endividamento", "BCB")
        add(du[min(len(du) - 1, 16)], "Setor externo (transações correntes, reservas)", "BCB")
        add(du[min(len(du) - 1, 20)], "Estatísticas fiscais (dívida, primário)", "BCB")
        add(du[min(len(du) - 1, 10)], "IBC-Br (prévia do PIB)", "BCB")
        add(du[min(len(du) - 1, 4)], "Balança comercial mensal", "MDIC/Secex")
        add(du[min(len(du) - 1, 2)], "FipeZap venda (RJ/SP)", "FipeZap")
        add(du[min(len(du) - 1, 6)], "FipeZap aluguel (RJ/SP)", "FipeZap")
        m += 1
        if m == 13:
            a, m = a + 1, 1
    return out


def montar(hoje=None, horizonte=45):
    hoje = hoje or datetime.now(timezone(timedelta(hours=-3))).date()
    ate = hoje + timedelta(days=horizonte)
    eventos = []
    try:
        eventos += ibge(hoje, ate)
    except Exception as e:
        print("  agenda IBGE falhou:", e)
    for c in COPOM:
        d = date.fromisoformat(c)
        if hoje <= d <= ate:
            eventos.append({"data": c, "evento": "Copom – decisão da Selic", "fonte": "BCB",
                            "estimada": c == "2027-12-08", "hora": "18:30"})
    d = hoje
    while d <= ate:  # Focus toda segunda
        if d.weekday() == 0:
            eventos.append({"data": d.isoformat(), "evento": "Boletim Focus (expectativas)",
                            "fonte": "BCB", "estimada": False, "hora": "08:25"})
        d += timedelta(days=1)
    eventos += estimadas(hoje, ate)
    # remove duplicatas (PNAD pode vir com 2 nomes)
    vistos, unicos = set(), []
    for e in sorted(eventos, key=lambda x: (x["data"], x["evento"])):
        k = (e["data"], e["evento"])
        if k not in vistos:
            vistos.add(k)
            e["dias"] = (date.fromisoformat(e["data"]) - hoje).days
            unicos.append(e)
    return unicos


if __name__ == "__main__":
    for e in montar():
        print(e["data"], f"(em {e['dias']}d)", "~" if e["estimada"] else " ", e["evento"], "-", e["fonte"])
