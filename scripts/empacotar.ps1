<#
.SYNOPSIS
Gera o executável e o instalador Windows x64 do Reorganizator Pro (Etapa 8).

.DESCRIPTION
1. Recria build\venv-dist com Python 3.14 e as versões de
   packaging\requisitos-empacotamento.txt, sem pacotes extras.
2. Roda o PyInstaller em modo onedir (packaging\reorganizator.spec).
3. Gera o Manual.html a partir do MANUAL.md.
4. Confere a origem, a versão e a licença de cada componente e monta a
   pasta licencas (scripts\componentes.py). Qualquer divergência interrompe.
5. Confere a versão do executável e a ausência do laboratório de migração.
6. Compila o instalador com o Inno Setup 6 e grava o SHA-256.

Compatível com o Windows PowerShell 5.1 e o PowerShell 7.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\empacotar.ps1
#>
[CmdletBinding()]
param(
    [string]$Saida,
    [switch]$ReusarAmbiente
)

$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$build = Join-Path $raiz 'build'
$ambiente = Join-Path $build 'venv-dist'
$python = Join-Path $ambiente 'Scripts\python.exe'
$trabalho = Join-Path $build 'pyinstaller'
$dist = Join-Path $build 'dist'
$pasta = Join-Path $dist 'Reorganizator Pro'
$requisitos = Join-Path $raiz 'packaging\requisitos-empacotamento.txt'
if (-not $Saida) { $Saida = Join-Path $build 'instalador' }

function Invoke-Etapa([string]$descricao, [scriptblock]$comando) {
    Write-Host "== $descricao"
    & $comando
    if ($LASTEXITCODE -ne 0) { throw "Falhou: $descricao (código $LASTEXITCODE)" }
}

$init = Get-Content (Join-Path $raiz 'src\reorganizator\__init__.py') -Raw
if ($init -notmatch '__version__ = "([^"]+)"') { throw 'Versão não encontrada.' }
$versao = $Matches[1]
$numeros = @($versao.Split('.') | Select-Object -First 3 | ForEach-Object {
    if ($_ -match '^\d+') { $Matches[0] } else { '0' }
})
while ($numeros.Count -lt 3) { $numeros += '0' }
$versaoArquivo = ($numeros + '0') -join '.'

if (-not $ReusarAmbiente -or -not (Test-Path $python)) {
    if (Test-Path $ambiente) { Remove-Item -Recurse -Force $ambiente }
    Invoke-Etapa 'Ambiente de empacotamento' { py -V:3.14 -m venv $ambiente }
    Invoke-Etapa 'Dependências fixadas' {
        & $python -m pip install --quiet --disable-pip-version-check -r $requisitos
    }
}
$esperado = Get-Content $requisitos | Where-Object { $_ -match '^[A-Za-z]' } |
    ForEach-Object { ($_ -replace '_', '-').ToLowerInvariant() } | Sort-Object
$instalado = & $python -m pip freeze --disable-pip-version-check |
    ForEach-Object { ($_ -replace '_', '-').ToLowerInvariant() } | Sort-Object
$diferenca = Compare-Object $esperado $instalado
if ($diferenca) {
    $diferenca | Format-Table | Out-String | Write-Host
    throw 'O ambiente de empacotamento difere de requisitos-empacotamento.txt.'
}

Invoke-Etapa 'PyInstaller (onedir)' {
    # Evita coletar DLLs de programas alheios ao pacote no PATH do terminal.
    $pathAnterior = $env:Path
    try {
        $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
        & $python -m PyInstaller --noconfirm --clean --log-level WARN `
            --distpath $dist --workpath $trabalho (Join-Path $raiz 'packaging\reorganizator.spec')
    } finally {
        $env:Path = $pathAnterior
    }
}
Invoke-Etapa 'Manual' {
    & $python (Join-Path $raiz 'scripts\manual.py') (Join-Path $raiz 'MANUAL.md') (Join-Path $pasta 'Manual.html')
}
Invoke-Etapa 'Componentes e licenças' {
    & $python (Join-Path $raiz 'scripts\componentes.py') `
        (Join-Path $trabalho 'reorganizator\componentes.json') $pasta | Out-Null
}

$cli = Join-Path $pasta 'reorganizator.exe'
$informada = (& $cli --versao).Trim()
if ($informada -ne "Reorganizator Pro $versao") { throw "Versão do executável: $informada" }
$ajuda = (& $cli --help) -join "`n"
if ($ajuda -match 'laboratorio-migracao') { throw 'O laboratório de migração entrou no pacote.' }

New-Item -ItemType Directory -Force $Saida | Out-Null
$Saida = (Resolve-Path $Saida).Path
$iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' }
Invoke-Etapa 'Instalador (Inno Setup)' {
    & $iscc /Q "/DVersao=$versao" "/DVersaoArquivo=$versaoArquivo" "/DOrigem=$pasta" `
        "/DSaida=$Saida" (Join-Path $raiz 'packaging\reorganizator.iss')
}

$instalador = Join-Path $Saida "ReorganizatorPro-$versao-instalador.exe"
$hash = (Get-FileHash -Algorithm SHA256 $instalador).Hash.ToLowerInvariant()
$nome = Split-Path $instalador -Leaf
Set-Content -Encoding ascii -Path "$instalador.sha256" -Value "$hash  $nome"
$commit = (git -C $raiz rev-parse --short HEAD)
$alterado = [bool](git -C $raiz status --porcelain --untracked-files=no)
[pscustomobject]@{
    versao        = $versao
    commit        = $commit
    arvore_limpa  = -not $alterado
    instalador    = $instalador
    tamanho_mb    = [math]::Round((Get-Item $instalador).Length / 1MB, 1)
    pasta_mb      = [math]::Round(((Get-ChildItem $pasta -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB, 1)
    sha256        = $hash
} | ConvertTo-Json
