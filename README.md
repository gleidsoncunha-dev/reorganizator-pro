# Reorganizator Pro

Inventário e classificação documental local para Windows x64 com Python 3.14. O aplicativo importa mapas, varre origens autorizadas, registra propostas de organização e apresenta indícios de duplicidade. As propostas ficam no catálogo local.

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

## Classificar e consultar propostas

Para classificar o inventário de ID 1, use o comando abaixo. Ele retorna um `classificacao_id` e o identificador da revisão de regras. Consultas de propostas e duplicidades recebem o ID da classificação.

```powershell
& $reorganizatorPython -m reorganizator classificar 1 --cadastro 'C:\Teste\cadastro.yaml'
& $reorganizatorPython -m reorganizator sugestoes 1 --estado manual --limite 30
& $reorganizatorPython -m reorganizator duplicidades 1
& $reorganizatorPython -m reorganizator duplicidades 1 --calcular-hash --limite-bytes 16777216 --limite-arquivos 25
```

Use o valor de `proximo_cursor` com `sugestoes --apos` para continuar a consulta. `duplicidades --pagina` e `--limite` paginam os grupos de cada tipo. As três consultas retornam JSON em UTF-8. Os resultados detalhados incluem caminhos e são destinados à revisão local.

Exemplo fictício de `cadastro.yaml`. Use uma pasta local protegida para guardar o cadastro. Códigos e matrículas ficam entre aspas para preservar zeros. Os prefixos são caminhos relativos exatos separados por `/`, com a caixa e os acentos do inventário. O ID de inventário pertence ao catálogo atual. Um prefixo vazio representa expressamente a raiz. Registre um vínculo por caminho histórico que tenha sido conferido.

```yaml
clientes:
  - id: empresa-exemplo
    codigo: "00041"
    tipo: PJ
    nome: EMPRESA EXEMPLO
    status: ativo
funcionarios:
  - id: pessoa-exemplo
    cliente: empresa-exemplo
    matricula: "001"
    nome: PESSOA EXEMPLO
vinculos:
  - inventario: 1
    prefixo: "Clientes/00041 - Exemplo antigo"
    cliente: empresa-exemplo
    evidencia: "Cadastro fictício conferido"
  - inventario: 1
    prefixo: "Clientes/00041 - Exemplo antigo/PESSOAL/001 - Exemplo"
    cliente: empresa-exemplo
    funcionario: pessoa-exemplo
    evidencia: "Matrícula fictícia conferida"
```

Sem o cadastro, itens com categoria de cliente ficam sem vínculo e seguem para revisão. Os tipos aceitos são `PJ`, `MEI`, `PF`, `RURAL`, `DOMESTICO` e `AVULSO`. Para editar a taxonomia, os aliases, os limites de confiança e os padrões de resíduos, copie os três YAMLs de [config](src/reorganizator/config) e indique a pasta com `classificar --regras`. Reexecutar com a mesma revisão reaproveita o resultado. Uma revisão nova preserva as propostas anteriores para consulta.

O hash SHA-256 compara o conteúdo de arquivos com o mesmo tamanho. Por padrão, o comando de duplicidades usa metadados e revalida resultados já registrados. A opção `--calcular-hash` autoriza uma leitura limitada, com padrão de 64 MiB e 100 arquivos por chamada. Ela usa arquivos regulares com localidade e identidade confirmadas em NTFS. Catálogos antigos migram na abertura. Para calcular hash de itens observados antes da etapa 3, faça uma nova varredura autorizada para coletar a impressão digital dos metadados. Itens alterados após o inventário também exigem uma nova varredura.

## Verificar o lote

```powershell
& $reorganizatorPython -m pytest -q
& $reorganizatorPython -m ruff check .
& $reorganizatorPython -m ruff format --check .
```

O [roadmap](ROADMAP.md) registra a validação e os próximos marcos, incluindo a homologação no provedor e a interface gráfica.
