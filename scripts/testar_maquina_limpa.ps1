<#
.SYNOPSIS
Roda o DIST-01 em uma máquina limpa descartável (Windows Sandbox).

.DESCRIPTION
O Windows Sandbox parte de um Windows recém-instalado, sem Python e sem os
programas desta estação, e é apagado ao fechar. Este script:

1. Monta, só para leitura, a pasta do instalador e a pasta scripts.
2. Monta uma pasta de resultado gravável em build\dist01-sandbox.
3. Desliga a rede da máquina descartável.
4. Ao entrar, roda scripts\verificar_instalacao.ps1 no Windows PowerShell 5.1.
5. Espera o dist01.json e mostra o resultado.

Requer o recurso opcional "Área Restrita do Windows"
(Containers-DisposableClientVM), que precisa de administrador e reinício
para ser habilitado.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\testar_maquina_limpa.ps1
#>
[CmdletBinding()]
param(
    [string]$Instalador,
    [int]$EsperaMinutos = 15
)

$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$sandbox = Join-Path $env:SystemRoot 'System32\WindowsSandbox.exe'
if (-not (Test-Path $sandbox)) {
    throw 'Windows Sandbox indisponível. Habilite o recurso Containers-DisposableClientVM (administrador e reinício).'
}
if (-not $Instalador) {
    $Instalador = Get-ChildItem (Join-Path $raiz 'build\instalador') -Filter 'ReorganizatorPro-*-instalador.exe' |
        Sort-Object LastWriteTime | Select-Object -Last 1 -ExpandProperty FullName
}
$Instalador = (Resolve-Path $Instalador).Path
$pastaInstalador = Split-Path $Instalador
$nome = Split-Path $Instalador -Leaf
$resultado = Join-Path $raiz 'build\dist01-sandbox'
if (Test-Path $resultado) { Remove-Item -Recurse -Force $resultado }
New-Item -ItemType Directory $resultado | Out-Null
$json = Join-Path $resultado 'dist01.json'

$comando = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\dist01\scripts\verificar_instalacao.ps1 ' +
    "-Instalador `"C:\dist01\instalador\$nome`" -Relatorio C:\dist01\resultado\dist01.json " +
    '*> C:\dist01\resultado\console.txt'
$wsb = @"
<Configuration>
  <Networking>Disable</Networking>
  <MappedFolders>
    <MappedFolder><HostFolder>$pastaInstalador</HostFolder><SandboxFolder>C:\dist01\instalador</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
    <MappedFolder><HostFolder>$(Join-Path $raiz 'scripts')</HostFolder><SandboxFolder>C:\dist01\scripts</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
    <MappedFolder><HostFolder>$resultado</HostFolder><SandboxFolder>C:\dist01\resultado</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>
  </MappedFolders>
  <LogonCommand><Command>$([Security.SecurityElement]::Escape($comando))</Command></LogonCommand>
</Configuration>
"@
$arquivoWsb = Join-Path $resultado 'dist01.wsb'
Set-Content -Encoding UTF8 -Path $arquivoWsb -Value $wsb
Start-Process $arquivoWsb
Write-Host "Windows Sandbox iniciado. Aguardando $json"

$limite = (Get-Date).AddMinutes($EsperaMinutos)
while (-not (Test-Path $json) -and (Get-Date) -lt $limite) { Start-Sleep -Seconds 5 }
if (-not (Test-Path $json)) { throw "Sem resultado em $EsperaMinutos minutos. Veja $resultado\console.txt." }
Start-Sleep -Seconds 2
$dados = Get-Content $json -Raw -Encoding UTF8 | ConvertFrom-Json
$dados.ambiente | Format-List | Out-String | Write-Host
$dados.verificacoes | Format-Table verificacao, ok, detalhe -AutoSize | Out-String -Width 200 | Write-Host
Write-Host "DIST-01 aprovado: $($dados.aprovado). Feche a janela do Windows Sandbox para descartá-lo."
if (-not $dados.aprovado) { exit 1 }
