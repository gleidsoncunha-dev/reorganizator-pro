<#
.SYNOPSIS
Smoke do DIST-01: instala, usa e desinstala o Reorganizator Pro em uma máquina limpa.

.DESCRIPTION
Roda no Windows PowerShell 5.1, sem Python. Usa somente uma pasta fictícia
criada em %TEMP% e um catálogo próprio, fora do catálogo padrão do usuário.

1. Registra o ambiente (Windows, Python e VC++ no PATH ou no registro).
2. Confere o SHA-256 do instalador com o arquivo .sha256 ao lado, se houver.
3. Instala em modo silencioso e confere arquivos, atalhos e registro.
4. Pela linha de comando instalada: versão, ausência do laboratório de
   migração, varredura, relatório, classificação, revisão, simulação,
   aprovação com prévia e exportação XLSX. Confere a origem antes e depois.
5. Abre a interface com o catálogo do teste e fecha a janela.
6. Desinstala e confere a remoção, preservando o catálogo do teste.

Grava o resultado em JSON e retorna 0 só se todas as verificações passarem.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File .\verificar_instalacao.ps1 -Instalador .\ReorganizatorPro-0.1.0rc1-instalador.exe
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Instalador,
    [string]$Relatorio,
    [switch]$ManterInstalacao
)

$ErrorActionPreference = 'Stop'
$Instalador = (Resolve-Path $Instalador).Path
$appId = '{0A1A70BB-36BB-4D89-8152-90201723959F}_is1'
$app = Join-Path $env:LOCALAPPDATA 'Programs\Reorganizator Pro'
$menu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Reorganizator Pro'
$chave = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$appId"
$base = Join-Path $env:TEMP ('rp-dist01-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$origem = Join-Path $base 'origem'
$catalogo = Join-Path $base 'catalogo'
if (-not $Relatorio) { $Relatorio = Join-Path $base 'dist01.json' }

$verificacoes = New-Object System.Collections.Generic.List[object]
function Add-Verificacao([string]$nome, [bool]$ok, $detalhe) {
    $verificacoes.Add([pscustomobject]@{ verificacao = $nome; ok = $ok; detalhe = $detalhe })
    $marca = if ($ok) { 'ok   ' } else { 'FALHA' }
    Write-Host "[$marca] $nome  $detalhe"
}

function Invoke-Cli {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Argumentos)
    # No PowerShell 5.1, texto no stderr de um executável vira erro com 'Stop'.
    $ErrorActionPreference = 'Continue'
    $saida = & $script:cli --catalogo $catalogo @Argumentos 2>&1
    $codigo = $LASTEXITCODE
    $texto = ($saida | ForEach-Object { "$_" }) -join "`n"
    if ($codigo -ne 0) { throw "reorganizator $($Argumentos -join ' ') retornou $codigo`n$texto" }
    return $texto | ConvertFrom-Json
}

function Get-Fotografia([string]$pasta) {
    Get-ChildItem -LiteralPath $pasta -Recurse -Force | Sort-Object FullName | ForEach-Object {
        # Pastas pelo nome: o NTFS atualiza a data da pasta com atraso após criar o arquivo.
        $relativo = $_.FullName.Substring($pasta.Length)
        if ($_.PSIsContainer) { "$relativo|pasta|$($_.Attributes)" }
        else {
            $hash = (Get-FileHash -LiteralPath $_.FullName).Hash
            '{0}|{1}|{2}|{3}|{4}' -f $relativo, $_.Length, $_.LastWriteTimeUtc.Ticks, $_.Attributes, $hash
        }
    }
}

New-Item -ItemType Directory -Force $base | Out-Null

# 1. Ambiente
$so = Get-CimInstance Win32_OperatingSystem
$pythonPath = @('python', 'python3', 'py') | Where-Object { Get-Command $_ -ErrorAction SilentlyContinue }
$vc = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
$ambiente = [ordered]@{
    windows      = "$($so.Caption) $($so.Version) $($so.OSArchitecture)"
    python_path  = @($pythonPath)
    vc_redist_x64 = if ($vc) { $vc.Version } else { $null }
    elevado      = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}
Write-Host ($ambiente | ConvertTo-Json -Compress)

$instaladoNesteTeste = $false
try {
    # 2. Integridade do instalador
    $hash = (Get-FileHash -Algorithm SHA256 $Instalador).Hash.ToLowerInvariant()
    $arquivoHash = "$Instalador.sha256"
    if (Test-Path $arquivoHash) {
        $esperado = ((Get-Content $arquivoHash -TotalCount 1) -split '\s+')[0].ToLowerInvariant()
        Add-Verificacao 'sha256 do instalador' ($hash -eq $esperado) $hash
    } else {
        Add-Verificacao 'sha256 do instalador' $true "$hash (sem arquivo .sha256 para comparar)"
    }
    if ((Get-Item $Instalador).Name -notmatch 'ReorganizatorPro-(.+)-instalador\.exe$') {
        throw 'Nome do instalador fora do padrão ReorganizatorPro-<versão>-instalador.exe.'
    }
    $versao = $Matches[1]

    # 3. Instalação silenciosa
    if (Test-Path $app) { throw "Já existe uma instalação em $app. Desinstale antes do teste." }
    if ((Test-Path $chave) -or (Test-Path $menu)) { throw "Registro ou atalhos preexistentes. Use uma máquina limpa." }
    $log = Join-Path $base 'instalacao.log'
    $processo = Start-Process $Instalador -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$log`"" -Wait -PassThru
    $instaladoNesteTeste = $processo.ExitCode -eq 0
    Add-Verificacao 'instalação silenciosa' ($processo.ExitCode -eq 0) "código $($processo.ExitCode)"
    $script:cli = Join-Path $app 'reorganizator.exe'
    $interface = Join-Path $app 'reorganizator-interface.exe'
    $faltando = @('reorganizator.exe', 'reorganizator-interface.exe', 'Manual.html',
        'licencas\LEIA-ME.md', 'licencas\componentes.json', 'licencas\LGPL-3.0.txt',
        'licencas\GPL-3.0.txt', '_internal\reorganizator\migrations\014_transfers.sql',
        '_internal\reorganizator\config\classification.yaml') |
        Where-Object { -not (Test-Path (Join-Path $app $_)) }
    Add-Verificacao 'arquivos instalados' ($faltando.Count -eq 0) ($faltando -join ', ')
    $atalhos = @(Get-ChildItem $menu -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object BaseName)
    Add-Verificacao 'atalhos do menu Iniciar' ($atalhos.Count -eq 3) ($atalhos -join ', ')
    $registro = Get-ItemProperty $chave -ErrorAction SilentlyContinue
    Add-Verificacao 'registro de desinstalação' ($registro -and $registro.DisplayVersion -eq $versao) "$($registro.DisplayVersion)"
    $componentes = Get-Content (Join-Path $app 'licencas\componentes.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $semLicenca = @($componentes | Where-Object { -not $_.licenca })
    Add-Verificacao 'licenças dos componentes' ($componentes.Count -gt 0 -and $semLicenca.Count -eq 0) "$($componentes.Count) componentes"

    # 4. Linha de comando instalada
    $informada = (& $script:cli --versao | Out-String).Trim()
    Add-Verificacao 'versão' ($informada -eq "Reorganizator Pro $versao") $informada
    $ErrorActionPreference = 'Continue'
    & $script:cli laboratorio-migracao preparar 2>&1 | Out-Null
    $codigoLab = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    Add-Verificacao 'laboratório de migração ausente' ($codigoLab -eq 2) "código $codigoLab"

    $arquivos = [ordered]@{
        '00041 - ALFA\FISCAL\01-2026 - DAS - PAGO.PDF' = 'aaaa'
        '00041 - ALFA\FISCAL\02-2026 - DAS.pdf'        = 'bb'
        '00042 - BETA\FISCAL\04-2026 - DAS.pdf'        = 'dddd'
        '00042 - BETA\Notas 100%_ok.txt'               = 'x'
    }
    foreach ($relativo in $arquivos.Keys) {
        $caminho = Join-Path $origem $relativo
        New-Item -ItemType Directory -Force (Split-Path $caminho) | Out-Null
        [IO.File]::WriteAllText($caminho, $arquivos[$relativo])
    }
    Start-Sleep -Seconds 1
    $antes = Get-Fotografia $origem

    $varredura = Invoke-Cli varrer $origem
    $inventario = $varredura.inventario_id
    Add-Verificacao 'varredura' ($varredura.estado -eq 'completo') "inventário $inventario, estado $($varredura.estado)"
    $resumoInventario = Invoke-Cli relatorio $inventario
    Add-Verificacao 'relatório' ($resumoInventario.inventario_id -eq $inventario) 'JSON'

    $cadastro = Join-Path $base 'cadastro.yaml'
    $yaml = @"
clientes:
  - {id: alfa, codigo: '00041', tipo: PJ, nome: EMPRESA ALFA, status: ativo}
  - {id: beta, codigo: '00042', tipo: MEI, nome: EMPRESA BETA, status: ativo}
vinculos:
  - {inventario: $inventario, prefixo: '00041 - ALFA', cliente: alfa, evidencia: conferido}
  - {inventario: $inventario, prefixo: '00042 - BETA', cliente: beta, evidencia: conferido}
"@
    [IO.File]::WriteAllText($cadastro, $yaml)
    $classificacao = Invoke-Cli classificar $inventario --cadastro $cadastro
    $idClassificacao = $classificacao.classificacao_id
    Add-Verificacao 'classificação' ($idClassificacao -gt 0) "classificação $idClassificacao"

    $propostas = Invoke-Cli sugestoes $idClassificacao --limite 50
    $alvo = @($propostas.itens | Where-Object { $_.origem -like '*01-2026 - DAS - PAGO.PDF' })[0]
    $revisao = Invoke-Cli revisar $idClassificacao --acao aceitar --caminho $alvo.origem
    Add-Verificacao 'revisão de proposta' ($null -ne $revisao) $alvo.origem

    $plano = Invoke-Cli simular $idClassificacao
    $idPlano = $plano.plano_id
    Add-Verificacao 'simulação' ($plano.operacoes.total -ge 3) "plano $idPlano, $($plano.operacoes.total) operações, $($plano.operacoes.liberadas) liberadas"
    $previa = Invoke-Cli aprovar $idPlano --todas
    $aprovacao = Invoke-Cli aprovar $idPlano --todas --confirmar $previa.revisao_plano
    $resumo = Invoke-Cli plano $idPlano --limite 1
    Add-Verificacao 'aprovação com prévia' ($resumo.decisoes.aprovada -ge 1) "código $($previa.revisao_plano), aprovadas $($resumo.decisoes.aprovada)"
    $exportacao = Invoke-Cli exportar $idPlano --tipo xlsx
    $xlsx = Get-ChildItem (Join-Path $catalogo 'exportacoes') -Filter *.xlsx
    Add-Verificacao 'exportação XLSX' (@($xlsx).Count -eq 1 -and $xlsx.Length -gt 0) "$($xlsx.Name), $($xlsx.Length) bytes"

    $depois = Get-Fotografia $origem
    $diferencas = Compare-Object $antes $depois
    if ($diferencas) { $diferencas | Format-Table -AutoSize | Out-String | Write-Host }
    Add-Verificacao 'origem intacta' ($null -eq $diferencas) "$(@($antes).Count) itens"

    # 5. Interface
    $janela = Start-Process $interface -ArgumentList '--catalogo', "`"$catalogo`"" -PassThru
    $titulo = $null
    $limite = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $limite -and -not $janela.HasExited) {
        Start-Sleep -Milliseconds 500
        $janela.Refresh()
        if ($janela.MainWindowHandle -ne 0 -and $janela.MainWindowTitle) { $titulo = $janela.MainWindowTitle; break }
    }
    Add-Verificacao 'interface abre' ($titulo -eq "Reorganizator Pro | Versão $versao") "$titulo"
    if (-not $janela.HasExited) {
        Start-Sleep -Seconds 3
        $null = $janela.CloseMainWindow()
        if (-not $janela.WaitForExit(20000)) { $janela.Kill(); Add-Verificacao 'interface fecha' $false 'encerrada à força' }
        else { Add-Verificacao 'interface fecha' ($janela.ExitCode -eq 0) "código $($janela.ExitCode)" }
    } else {
        Add-Verificacao 'interface fecha' $false "a janela terminou sozinha com código $($janela.ExitCode)"
    }
}
catch {
    Add-Verificacao 'execução do roteiro' $false $_.Exception.Message
}
finally {
    # 6. Desinstalação
    $desinstalador = Join-Path $app 'unins000.exe'
    if ($instaladoNesteTeste -and -not $ManterInstalacao -and (Test-Path $desinstalador)) {
        Start-Process $desinstalador -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
        $limite = (Get-Date).AddSeconds(60)
        while ((Test-Path (Join-Path $app 'reorganizator.exe')) -and (Get-Date) -lt $limite) { Start-Sleep -Milliseconds 500 }
        Start-Sleep -Seconds 2
        $restos = @(Get-ChildItem $app -Recurse -Force -ErrorAction SilentlyContinue)
        Add-Verificacao 'desinstalação remove o programa' ((-not (Test-Path $app)) -or $restos.Count -eq 0) "$($restos.Count) itens restantes"
        Add-Verificacao 'desinstalação remove atalhos e registro' ((-not (Test-Path $menu)) -and (-not (Test-Path $chave))) ''
        Add-Verificacao 'catálogo do usuário preservado' (Test-Path (Join-Path $catalogo 'catalog.sqlite3')) $catalogo
    }
    $falhas = @($verificacoes | Where-Object { -not $_.ok })
    [ordered]@{
        criterio     = 'DIST-01'
        data         = (Get-Date).ToString('s')
        instalador   = (Split-Path $Instalador -Leaf)
        ambiente     = $ambiente
        aprovado     = ($falhas.Count -eq 0)
        verificacoes = $verificacoes
    } | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 $Relatorio
    Write-Host "Resultado gravado em $Relatorio"
}
if ($falhas.Count -gt 0) { exit 1 }
exit 0
