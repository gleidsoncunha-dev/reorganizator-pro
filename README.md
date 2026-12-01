# Reorganizator Pro

Inventário local para Windows x64 com Python 3.14. O lote atual oferece comandos para importar um mapa, varrer uma pasta autorizada e consultar o resumo do inventário.

## Executar no PowerShell

Abra o terminal do Codex na pasta do projeto.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$reorganizatorPython = '.\.venv\Scripts\python.exe'
& $reorganizatorPython -m reorganizator --versao
```

Comece com uma pasta ou um mapa fictício. Use `importar` para mapas de diretórios produzidos com `TREE /A`, sem a opção `/F`. Para um mapa na codificação OEM do Windows com cabeçalho em inglês, informe `--codificacao oem` após o comando `importar`.

```powershell
& $reorganizatorPython -m reorganizator importar 'C:\Teste\mapa.txt'
& $reorganizatorPython -m reorganizator varrer 'C:\Teste\origem-ficticia'
& $reorganizatorPython -m reorganizator retomar
& $reorganizatorPython -m reorganizator --formato csv relatorio 1
```

Use o `inventario_id` retornado pelo comando ao consultar um relatório. `Ctrl+C` interrompe a varredura e a última pasta em processamento volta a ser lida em `retomar`. A saída padrão é JSON. O CSV inclui os mesmos totais por seção e pode ser redirecionado para um arquivo em uma pasta local protegida.

Por padrão, o catálogo fica em `%LOCALAPPDATA%\ReorganizatorPro`. A opção `--catalogo` aceita uma pasta dedicada em volume local com permissões do Windows, fora do repositório e da origem. O processo cria a pasta final quando necessário. O diretório pai deve existir.

O relatório usa `completo` quando a fila termina sem erros dentro da política de exclusões, `parcial` quando houve falhas e `em_andamento` quando ainda há trabalho na fila. Pastas excluídas durante a varredura contam como uma exclusão cada. Os descendentes ficam fora da leitura. No mapa, os ramos excluídos também contabilizam descendentes que constam no TXT. A saída contém tipos, contagens e motivos genéricos. Tamanho e número de pastas vazias aparecem como indefinidos no modo mapa.

## Verificar o lote

```powershell
& $reorganizatorPython -m pytest -q
& $reorganizatorPython -m ruff check .
& $reorganizatorPython -m ruff format --check .
```

O [roadmap](ROADMAP.md) registra a validação e os próximos marcos. A homologação no provedor real e a interface gráfica pertencem às próximas etapas.
