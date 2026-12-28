' Dispara uma rotina do painel no GitHub sem abrir janela (usado pelo Agendador de Tarefas do Windows).
' Uso: wscript disparar.vbs mercado.yml   |   wscript disparar.vbs atualizar.yml -f avisar=true
Dim args, i
For i = 0 To WScript.Arguments.Count - 1
  args = args & " " & WScript.Arguments(i)
Next
CreateObject("WScript.Shell").Run """C:\Program Files\GitHub CLI\gh.exe"" workflow run" & args & " -R ivilanova/painel-economico", 0, True
