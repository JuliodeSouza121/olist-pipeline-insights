<#
.SYNOPSIS
    Agenda o pipeline no Agendador de Tarefas do Windows: roda sozinho todo dia, no horário escolhido.

.DESCRIPTION
    Cada execução libera o próximo mês da simulação e passa pelas 4 etapas
    (ingestão -> métricas -> insights -> envio). Roda sem abrir janela (pythonw.exe),
    só para o usuário atual e sem precisar de administrador.

.EXAMPLE
    .\scripts\agendar_tarefa.ps1                   # agenda todo dia às 08:00
    .\scripts\agendar_tarefa.ps1 -Horario 07:30    # outro horário
    .\scripts\agendar_tarefa.ps1 -Status           # próxima execução e resultado da última
    .\scripts\agendar_tarefa.ps1 -Executar         # roda agora, para testar
    .\scripts\agendar_tarefa.ps1 -Remover          # desfaz o agendamento
#>
param(
    [string]$Horario = "08:00",
    [switch]$Status,
    [switch]$Executar,
    [switch]$Remover
)

$ErrorActionPreference = "Stop"
$NomeTarefa = "Pipeline Olist - insights mensais"
$Raiz = Split-Path -Parent $PSScriptRoot                  # pasta do projeto (este script fica em scripts\)
$Python = Join-Path $Raiz ".venv\Scripts\pythonw.exe"     # pythonw = Python sem janela de terminal

function Get-Tarefa { Get-ScheduledTask -TaskName $NomeTarefa -ErrorAction SilentlyContinue }

if ($Remover) {
    if (Get-Tarefa) { Unregister-ScheduledTask -TaskName $NomeTarefa -Confirm:$false; "Agendamento removido." }
    else { "A tarefa não estava agendada." }
    return
}

if ($Status) {
    $tarefa = Get-Tarefa
    if (-not $tarefa) { "A tarefa não está agendada."; return }
    $info = Get-ScheduledTaskInfo -TaskName $NomeTarefa
    $significado = @{ 0 = "ok"; 1 = "falha (veja logs\pipeline.log)"; 2 = "já havia outra execução"; 267011 = "ainda não rodou"; 267009 = "rodando agora" }
    $codigo = [int]$info.LastTaskResult
    $texto = if ($significado.ContainsKey($codigo)) { $significado[$codigo] } else { "código do Windows" }
    [pscustomobject]@{
        Tarefa           = $NomeTarefa
        Estado           = $tarefa.State
        ProximaExecucao  = $info.NextRunTime
        UltimaExecucao   = $info.LastRunTime
        UltimoResultado  = "$codigo = $texto"
    } | Format-List
    return
}

if ($Executar) {
    if (-not (Get-Tarefa)) { throw "A tarefa não está agendada. Rode o script sem parâmetros primeiro." }
    Start-ScheduledTask -TaskName $NomeTarefa
    "Execução iniciada em segundo plano. Acompanhe em logs\pipeline.log ou com -Status."
    return
}

# ---------------- Agendar ----------------
if (-not (Test-Path $Python)) { throw "Ambiente virtual não encontrado ($Python). Crie com: python -m venv .venv" }

$acao = New-ScheduledTaskAction -Execute $Python -Argument "-m src.pipeline.orquestrador --simular" -WorkingDirectory $Raiz
$gatilho = New-ScheduledTaskTrigger -Daily -At $Horario
$configuracao = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries
# -StartWhenAvailable: se o PC estava desligado no horário, roda assim que for ligado
# -MultipleInstances IgnoreNew: não abre uma segunda execução (o orquestrador também tem a própria trava)
# -ExecutionTimeLimit: se travar, o Windows encerra depois de 30 minutos

Register-ScheduledTask -TaskName $NomeTarefa -Action $acao -Trigger $gatilho -Settings $configuracao `
    -Description "Libera o próximo mês da simulação Olist e roda ingestão, métricas, insights e envio." -Force | Out-Null

"Tarefa '$NomeTarefa' agendada: todo dia às $Horario."
"Para conferir: .\scripts\agendar_tarefa.ps1 -Status"
