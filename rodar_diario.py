"""Rotina diária (agendada para 8h no Agendador de Tarefas do Windows).

1. Coleta todas as séries (detecta divulgações novas).
2. Monta a agenda de próximas divulgações.
3. Gera painel.html (gráficos + tabelas + alertas).
4. Grava alertas/AAAA-MM-DD.txt, mostra notificação do Windows e abre o painel no Chrome.

Uso:  python rodar_diario.py            (rotina completa)
      python rodar_diario.py --sem-abrir (não abre o Chrome nem notifica)
"""
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import agenda  # noqa: E402
import coletar  # noqa: E402

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]
JANELA_DIAS = 7  # avisar com até 7 dias de antecedência


def gerar_painel(dados, eventos, novidades):
    tpl = (BASE / "template.html").read_text(encoding="utf-8")
    js = (BASE / "lib" / "echarts.min.js").read_text(encoding="utf-8")
    html = (tpl.replace("/*ECHARTS*/", js)
               .replace("/*DADOS*/", json.dumps(dados, ensure_ascii=False))
               .replace("/*AGENDA*/", json.dumps(eventos, ensure_ascii=False))
               .replace("/*NOVIDADES*/", json.dumps(novidades, ensure_ascii=False)))
    (BASE / "painel.html").write_text(html, encoding="utf-8")


def fmt(v, un):
    d = 0 if un in ("pontos", "R$/m²") or un.startswith("US$ milhões") else 2
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".") + f" {un}"


def texto_alerta(eventos, novidades):
    linhas = []
    if novidades:
        linhas.append("SAIU (painel atualizado):")
        for n in novidades:
            linhas.append(f"  • {n['nome']}: {fmt(n['valor'], n['unidade'])} ({n['periodo']}; anterior {fmt(n['anterior'], n['unidade'])})")
            if n.get("nota"):
                linhas.append(f"    {n['nota']}")
    hoje = [e for e in eventos if e["dias"] == 0]
    if hoje:
        linhas.append("HOJE:")
        linhas += [f"  • {'~' if e['estimada'] else ''}{e['evento']}{' às ' + e['hora'] if e.get('hora') else ''} ({e['fonte']})" for e in hoje]
    prox = [e for e in eventos if 0 < e["dias"] <= JANELA_DIAS and not e["evento"].startswith("Boletim Focus")]
    if prox:
        linhas.append("ATENÇÃO – PRÓXIMOS DIAS:")
        for e in prox:
            d = e["data"].split("-")
            linhas.append(f"  • daqui a {e['dias']} dia{'s' if e['dias'] > 1 else ''} ({d[2]}/{d[1]}): "
                          f"{'~' if e['estimada'] else ''}{e['evento']} ({e['fonte']})")
    return "\n".join(linhas) or "Nenhuma divulgação relevante nos próximos 7 dias."


def notificar(titulo, corpo):
    """Notificação nativa do Windows (toast) via PowerShell."""
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "''")
    corpo = esc(corpo[:600])
    ps = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast duration="long"><visual><binding template="ToastGeneric"><text>{esc(titulo)}</text><text>{corpo}</text></binding></visual></toast>')
$app = '{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)


def abrir_chrome():
    url = (BASE / "painel.html").as_uri()
    for c in CHROME:
        if Path(c).exists():
            subprocess.Popen([c, url])
            return
    import webbrowser
    webbrowser.open(url)


def main():
    abrir = "--sem-abrir" not in sys.argv
    silencioso = "--silencioso" in sys.argv  # checagens de 12h/19h: só avisa se saiu algo
    print("Coletando séries...")
    dados, novidades = coletar.coletar()
    if silencioso:
        eventos = agenda.montar()
        if novidades:
            hoje_txt = date.today().isoformat()
            antigos = [n for n in dados.get("historico_novidades", [])
                       if n.get("detectado", "").startswith(hoje_txt) and n not in novidades]
            gerar_painel(dados, eventos, novidades + antigos)
            txt = texto_alerta([], novidades)
            arq = BASE / "alertas" / f"{hoje_txt}.txt"
            anterior = arq.read_text(encoding="utf-8") if arq.exists() else ""
            arq.write_text(anterior + "\n\n" + txt, encoding="utf-8")
            notificar("Painel Econômico – saiu dado novo", txt)
        return
    print("Montando agenda...")
    eventos = agenda.montar()
    gerar_painel(dados, eventos, novidades)
    txt = texto_alerta(eventos, novidades)
    pasta = BASE / "alertas"
    pasta.mkdir(exist_ok=True)
    (pasta / f"{date.today():%Y-%m-%d}.txt").write_text(txt, encoding="utf-8")
    print("\n" + txt)
    if abrir:
        notificar("Painel Econômico – alertas do dia", txt)
        abrir_chrome()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        (BASE / "alertas" / "erro.log").write_text(traceback.format_exc(), encoding="utf-8")
        notificar("Painel Econômico – erro", "A atualização falhou. Veja alertas\\erro.log")
        raise
