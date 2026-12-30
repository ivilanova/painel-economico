"""Coleta séries econômicas do Brasil (BCB/SGS, IBGE/SIDRA, Yahoo, FipeZap).

Gera dados/brasil.json e devolve a lista de "novidades" (séries que ganharam
um novo período desde a última coleta).
"""
import io
import json
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
ARQ = BASE / "dados" / "brasil.json"
INICIO = "1994-01"
BRT = timezone(timedelta(hours=-3))  # horário de Brasília (sem horário de verão desde 2019)
UA = {"User-Agent": "Mozilla/5.0 (painel-economico)"}


def baixar(url, tentativas=3):
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except Exception:
            if i == tentativas - 1:
                raise
            time.sleep(3 * (i + 1))


# ---------------------------------------------------------------- BCB / SGS
def sgs(codigo, inicio="01/01/1994"):
    hoje = datetime.now(BRT).strftime("%d/%m/%Y")
    url = (f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
           f"?formato=json&dataInicial={inicio}&dataFinal={hoje}")
    out = []
    for p in json.loads(baixar(url)):
        d, m, a = p["data"].split("/")
        try:
            out.append([f"{a}-{m}", float(p["valor"])])
        except ValueError:
            pass
    return out


def sgs_ultimo(codigo):
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados/ultimos/1?formato=json"
    p = json.loads(baixar(url))[0]
    return p["data"], float(p["valor"])


# Grupo -> (código SGS, id, nome, unidade, frequência)
SGS = [
    ("Atividade", 7326, "pib_var_anual", "PIB – crescimento real anual", "%", "A"),
    ("Atividade", 1207, "pib_rs_anual", "PIB nominal anual", "R$ trilhões", "A"),
    ("Atividade", 4380, "pib_mensal", "PIB mensal (valores correntes)", "R$ bilhões", "M"),
    ("Atividade", 24363, "ibcbr", "IBC-Br (prévia do PIB, dessaz.)", "índice", "M"),
    ("Trabalho", 24369, "desemprego", "Taxa de desocupação (PNAD)", "%", "M"),
    ("Trabalho", 1619, "salario_min", "Salário mínimo nominal", "R$", "M"),
    ("Inflação", 433, "ipca_m", "IPCA – variação mensal", "%", "M"),
    ("Inflação", 13522, "ipca_12m", "IPCA – acumulado 12 meses", "%", "M"),
    ("Inflação", 189, "igpm_m", "IGP-M – variação mensal", "%", "M"),
    ("Juros", 4189, "selic", "Selic efetiva (a.a.)", "% a.a.", "M"),
    ("Câmbio", 3698, "dolar", "Dólar PTAX – média mensal (venda)", "R$/US$", "M"),
    ("Setor externo", 22707, "bal_saldo", "Balança comercial – saldo", "US$ milhões", "M"),
    ("Setor externo", 22708, "bal_exp", "Exportações de bens", "US$ milhões", "M"),
    ("Setor externo", 22709, "bal_imp", "Importações de bens", "US$ milhões", "M"),
    ("Setor externo", 22701, "trans_corr", "Transações correntes – saldo", "US$ milhões", "M"),
    ("Setor externo", 3546, "reservas", "Reservas internacionais", "US$ milhões", "M"),
    ("Crédito", 21082, "inad_total", "Inadimplência – total", "%", "M"),
    ("Crédito", 21084, "inad_pf", "Inadimplência – pessoas físicas", "%", "M"),
    ("Crédito", 21083, "inad_pj", "Inadimplência – pessoas jurídicas", "%", "M"),
    ("Crédito", 29037, "endiv_fam", "Endividamento das famílias (c/ habitacional)", "% da renda", "M"),
    ("Crédito", 29038, "endiv_fam_sh", "Endividamento das famílias (s/ habitacional)", "% da renda", "M"),
    ("Crédito", 29034, "comprom_renda", "Comprometimento de renda das famílias", "% da renda", "M"),
    ("Crédito", 20622, "credito_pib", "Crédito total / PIB", "% PIB", "M"),
    ("Crédito", 20624, "credito_pf_pib", "Crédito a pessoas físicas / PIB", "% PIB", "M"),
    ("Crédito", 20623, "credito_pj_pib", "Crédito a empresas (PJ) / PIB", "% PIB", "M"),
    ("Fiscal", 13762, "divida_bruta", "Dívida bruta do governo geral", "% PIB", "M"),
    ("Fiscal", 4513, "divida_liquida", "Dívida líquida do setor público", "% PIB", "M"),
    ("Fiscal", 5793, "primario", "Déficit primário 12m (+ = déficit)", "% PIB", "M"),
    ("Fiscal", 5727, "nominal", "Déficit nominal 12m (+ = déficit)", "% PIB", "M"),
]
ESCALA = {"pib_rs_anual": 1e-12, "pib_mensal": 1e-3}
# Antes do Plano Real (jul/1994) o BCB publica valores em cruzeiros reais: 1 real = 2.750 CR$.
EM_CRUZEIRO_REAL = {"dolar", "salario_min"}


# ---------------------------------------------------------------- IBGE / SIDRA
COMP = {"90707": "PIB", "93404": "Consumo das famílias (C)", "93405": "Consumo do governo (G)",
        "93406": "Investimento – FBCF (I)", "93407": "Exportações (X)", "93408": "Importações (M)",
        "102880": "Variação de estoques"}


def sidra(tabela, variavel, cats=None):
    url = f"https://apisidra.ibge.gov.br/values/t/{tabela}/n1/all/v/{variavel}/p/all"
    if cats:
        url += f"/c11255/{','.join(cats)}"
    linhas = json.loads(baixar(url))
    cab, linhas = linhas[0], linhas[1:]
    kper = next(k for k, v in cab.items() if v.startswith("Trimestre (Código)"))
    kcat = next((k for k, v in cab.items() if v.startswith("Setores e subsetores (Código)")), None)
    res = defaultdict(list)
    for l in linhas:
        try:
            v = float(l["V"])
        except ValueError:
            continue
        p = l[kper]  # 199601
        mes = (int(p[4:]) - 1) * 3 + 1
        res[l[kcat] if kcat else "x"].append([f"{p[:4]}-{mes:02d}", v])
    return res


# ---------------------------------------------------------------- Ibovespa
def ibovespa():
    y = json.loads(baixar("https://query1.finance.yahoo.com/v8/finance/chart/%5EBVSP?range=max&interval=1mo"))
    r = y["chart"]["result"][0]
    out = {}
    for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
        if c is not None:
            d = datetime.fromtimestamp(t + 12 * 3600, timezone.utc)
            out[f"{d.year}-{d.month:02d}"] = round(c, 0)
    ultimo = r["meta"].get("regularMarketPrice")
    return sorted(out.items()), ultimo


# ---------------------------------------------------------------- FipeZap
def fipezap():
    import openpyxl
    b = baixar("https://downloads.fipe.org.br/indices/fipezap/fipezap-serieshistoricas.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(b), read_only=True, data_only=True)
    res = {}
    for aba, sig in [("Rio de Janeiro", "rj"), ("São Paulo", "sp")]:
        linhas = list(wb[aba].iter_rows(values_only=True))
        bloco = linhas[1]  # Venda / Locação
        tipo = linhas[2]   # Número-Índice / Var... / Preço médio
        col = linhas[3]    # Total / 1D ...
        atual = None
        idx = {}
        for j in range(len(col)):
            if bloco[j]:
                atual = bloco[j]
            if tipo[j]:
                t = tipo[j]
            if col[j] == "Total":
                idx.setdefault((atual, t), j)  # 1º bloco = residencial
        def serie(chave):
            j = idx[chave]
            out = []
            for l in linhas[4:]:
                if isinstance(l[1], datetime) and isinstance(l[j], (int, float)):
                    out.append([f"{l[1].year}-{l[1].month:02d}", float(l[j])])
            return out
        res[sig] = {
            "venda_idx": serie(("Venda", "Número-Índice")),
            "venda_m2": serie(("Venda", "Preço médio (R$/m²)")),
            "aluguel_idx": serie(("Locação", "Número-Índice")),
            "aluguel_m2": next((serie(k) for k in idx if k[0] == "Locação" and k[1].startswith("Preço médio")), []),
        }
    return res


# ---------------------------------------------------------------- Focus
def focus():
    out = {}
    for ind in ["IPCA", "Selic", "PIB Total", "Câmbio"]:
        filtro = f"Indicador eq '{ind}' and baseCalculo eq 0"
        url = ("https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoAnuais?"
               + urllib.parse.urlencode({"$top": "20", "$filter": filtro, "$orderby": "Data desc",
                                         "$format": "json"}, quote_via=urllib.parse.quote))
        try:
            vals = json.loads(baixar(url))["value"]
        except Exception as e:
            print("  Focus", ind, "falhou:", e)
            continue
        if not vals:
            continue
        ult = vals[0]["Data"]
        out[ind] = {"data": ult, "anos": {v["DataReferencia"]: v["Mediana"] for v in vals if v["Data"] == ult}}
    return out


# ---------------------------------------------------------------- derivadas
def acum12(serie):
    out = []
    for i in range(11, len(serie)):
        f = 1.0
        for _, v in serie[i - 11:i + 1]:
            f *= 1 + v / 100
        out.append([serie[i][0], round((f - 1) * 100, 2)])
    return out


def anual(serie, modo):
    g = defaultdict(list)
    for p, v in serie:
        g[p[:4]].append(v)
    out = []
    for a, vs in sorted(g.items()):
        if modo == "soma" and len(vs) == 12:
            out.append([a + "-01", round(sum(vs), 1)])
        elif modo == "comp" and len(vs) == 12:
            f = 1.0
            for v in vs:
                f *= 1 + v / 100
            out.append([a + "-01", round((f - 1) * 100, 2)])
    return out


def var12(serie):
    d = dict(serie)
    out = []
    for p, v in serie:
        a, m = p.split("-")
        ant = d.get(f"{int(a) - 1}-{m}")
        if ant:
            out.append([p, round((v / ant - 1) * 100, 2)])
    return out


# ---------------------------------------------------------------- principal
def texto_salario(series):
    """Ex.: 'R$ 1.621 · em dólar US$ 286 (nov/2026) · real: +2,2% em 12 meses'."""
    f = lambda v: f"{v:,.0f}".replace(",", ".")
    nom = series["salario_min"]["dados"]
    partes = [f"R$ {f(nom[-1][1])}"]
    usd = series.get("salario_usd", {}).get("dados")
    if usd:
        p = usd[-1][0]
        partes.append(f"em dólar US$ {f(usd[-1][1])} ({p[5:7]}/{p[:4]})")
    real = series.get("salario_real", {}).get("dados")
    if real and len(real) > 12:
        var = (real[-1][1] / real[-13][1] - 1) * 100
        partes.append(f"ganho real em 12 meses: {var:+.1f}%".replace(".", ","))
    return " · ".join(partes)


def coletar():
    antigo = json.loads(ARQ.read_text(encoding="utf-8")) if ARQ.exists() else {"series": {}}
    series = {}

    def add(sid, grupo, nome, unidade, freq, dados, fonte):
        dados = [[p, round(v, 4)] for p, v in dados if p >= INICIO]
        if dados:
            series[sid] = {"grupo": grupo, "nome": nome, "unidade": unidade,
                           "freq": freq, "fonte": fonte, "dados": dados}

    for grupo, cod, sid, nome, un, fr in SGS:
        try:
            dados = sgs(cod)
            esc = ESCALA.get(sid, 1)
            if sid in EM_CRUZEIRO_REAL:
                dados = [[p, v / 2750 if p < "1994-07" else v] for p, v in dados]
            add(sid, grupo, nome, un, fr, [[p, v * esc] for p, v in dados], f"BCB/SGS {cod}")
            print(f"  ok {sid} ({len(dados)})")
        except Exception as e:
            print(f"  ERRO {sid}: {e}")
            if sid in antigo["series"]:
                series[sid] = antigo["series"][sid]

    # derivadas
    if "igpm_m" in series:
        add("igpm_12m", "Inflação", "IGP-M – acumulado 12 meses", "%", "M",
            acum12(sgs(189, "01/01/1993")), "BCB/SGS 189 (calc.)")
        add("igpm_ano", "Inflação", "IGP-M – no ano", "%", "A", anual(series["igpm_m"]["dados"], "comp"), "calc.")
    if "salario_min" in series and "ipca_m" in series:
        # Salário real: corrigido pelo IPCA até o último mês divulgado (R$ de hoje)
        idx, i = {}, 1.0
        for p, v in series["ipca_m"]["dados"]:
            i *= 1 + v / 100
            idx[p] = i
        ult_p = max(idx)
        sal = series["salario_min"]["dados"]
        add("salario_real", "Trabalho", f"Salário mínimo real (R$ de {ult_p[5:7]}/{ult_p[:4]}, pelo IPCA)", "R$", "M",
            [[p, v * i / idx.get(p, i)] for p, v in sal if p in idx or p > ult_p], "BCB/SGS 1619 e 433 (calc.)")
    if "salario_min" in series and "dolar" in series:
        dol = dict(series["dolar"]["dados"])
        add("salario_usd", "Trabalho", "Salário mínimo em dólar (PTAX média do mês)", "US$", "M",
            [[p, v / dol[p]] for p, v in series["salario_min"]["dados"] if dol.get(p)], "BCB/SGS 1619 e 3698 (calc.)")
    if "ipca_m" in series:
        add("ipca_ano", "Inflação", "IPCA – no ano", "%", "A", anual(series["ipca_m"]["dados"], "comp"), "calc.")
    for k, nome in [("bal_saldo", "Balança comercial – saldo anual"), ("bal_exp", "Exportações – total anual"),
                    ("bal_imp", "Importações – total anual")]:
        if k in series:
            add(k + "_ano", "Setor externo", nome, "US$ bilhões", "A",
                [[p, v / 1000] for p, v in anual(series[k]["dados"], "soma")], "calc.")

    # Contas nacionais (C+I+G+X-M)
    try:
        corr = sidra(1846, 585, list(COMP))
        tx = sidra(5932, 6561, [c for c in COMP if c != "102880"])
        qq = sidra(5932, 6564, ["90707"])
        inv = sidra(6727, 2517)
        pib = dict(corr["90707"])
        for c, nome in COMP.items():
            if c == "90707":
                continue
            add(f"cn_part_{c}", "PIB pela demanda", f"{nome} – % do PIB", "% PIB", "T",
                [[p, v / pib[p] * 100 * (-1 if c == "93408" else 1)] for p, v in corr[c] if p in pib],
                "IBGE/SIDRA 1846")
        for c, nome in COMP.items():
            if c in tx:
                add(f"cn_var_{c}", "PIB pela demanda", f"{nome} – var. real vs mesmo tri. ano ant.", "%", "T",
                    tx[c], "IBGE/SIDRA 5932")
        add("pib_tri_qoq", "Atividade", "PIB – var. trimestral (dessaz.)", "%", "T", qq["90707"], "IBGE/SIDRA 5932")
        add("pib_tri_rs", "Atividade", "PIB trimestral (valores correntes)", "R$ bilhões", "T",
            [[p, v / 1000] for p, v in corr["90707"]], "IBGE/SIDRA 1846")
        add("taxa_invest", "Investimento", "Taxa de investimento (FBCF / PIB)", "% PIB", "T", inv["x"],
            "IBGE/SIDRA 6727")
        print("  ok contas nacionais")
    except Exception as e:
        print("  ERRO contas nacionais:", e)
        for k, v in antigo["series"].items():
            if k.startswith("cn_") or k in ("pib_tri_qoq", "pib_tri_rs", "taxa_invest"):
                series.setdefault(k, v)

    ultimos = {}
    try:
        ibov, ult = ibovespa()
        add("ibovespa", "Bolsa", "Ibovespa – fechamento mensal", "pontos", "M", ibov, "Yahoo Finance ^BVSP")
        add("ibovespa_12m", "Bolsa", "Ibovespa – variação em 12 meses", "%", "M", var12(ibov), "calc.")
        ultimos["Ibovespa"] = ult
        print("  ok ibovespa")
    except Exception as e:
        print("  ERRO ibovespa:", e)
        for k in ("ibovespa", "ibovespa_12m"):
            if k in antigo["series"]:
                series[k] = antigo["series"][k]

    try:
        fz = fipezap()
        for sig, cid in [("rj", "Rio de Janeiro"), ("sp", "São Paulo")]:
            f = fz[sig]
            add(f"imov_venda_12m_{sig}", "Imóveis", f"Preço de venda – {cid} – var. 12m", "%", "M",
                var12(f["venda_idx"]), "FipeZap")
            add(f"imov_aluguel_12m_{sig}", "Imóveis", f"Aluguel – {cid} – var. 12m", "%", "M",
                var12(f["aluguel_idx"]), "FipeZap")
            add(f"imov_venda_m2_{sig}", "Imóveis", f"Preço médio de venda – {cid}", "R$/m²", "M",
                f["venda_m2"], "FipeZap")
            if f["aluguel_m2"]:
                add(f"imov_aluguel_m2_{sig}", "Imóveis", f"Aluguel médio – {cid}", "R$/m² mês", "M",
                    f["aluguel_m2"], "FipeZap")
        print("  ok fipezap")
    except Exception as e:
        print("  ERRO fipezap:", e)
        for k, v in antigo["series"].items():
            if k.startswith("imov_"):
                series.setdefault(k, v)

    for nome, cod in [("Selic meta", 432), ("Dólar PTAX", 1)]:
        try:
            d, v = sgs_ultimo(cod)
            ultimos[nome] = v
            ultimos[nome + " (data)"] = d
        except Exception:
            pass

    fc = focus() or antigo.get("focus", {})

    # novidades: série com período mais recente que na coleta anterior
    novidades = []
    for sid, s in series.items():
        velho = antigo["series"].get(sid)
        if velho and s["dados"] and velho["dados"] and s["dados"][-1][0] > velho["dados"][-1][0]:
            # salário mínimo: avisa só quando muda de valor (reajuste); real e em dólar vão junto
            if sid in ("salario_real", "salario_usd"):
                continue
            if sid == "salario_min" and s["dados"][-1][1] == velho["dados"][-1][1]:
                continue
            n = {"id": sid, "nome": s["nome"], "periodo": s["dados"][-1][0],
                 "valor": s["dados"][-1][1], "anterior": velho["dados"][-1][1],
                 "unidade": s["unidade"], "freq": s["freq"]}
            if sid == "salario_min":
                n["nome"] = "Salário mínimo – novo valor"
                n["nota"] = texto_salario(series)
            novidades.append(n)

    out = {"pais": "Brasil", "atualizado": datetime.now(BRT).strftime("%Y-%m-%d %H:%M"),
           "series": series, "ultimos": ultimos, "focus": fc,
           "historico_novidades": (novidades + antigo.get("historico_novidades", []))[:60]}
    for n in novidades:
        n["detectado"] = out["atualizado"]
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out, novidades


if __name__ == "__main__":
    dados, nov = coletar()
    print(len(dados["series"]), "séries;", len(nov), "novidades")
