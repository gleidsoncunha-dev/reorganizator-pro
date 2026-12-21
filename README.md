# Reorganizator Pro

Inventário, classificação e simulação documental local para Windows x64 com Python 3.14, com linha de comando e interface gráfica PySide6. O aplicativo importa mapas, varre origens autorizadas, registra propostas de organização, apresenta indícios de duplicidade e simula o plano de reorganização com revisão e exportação. Propostas, planos e revisões ficam no catálogo local. A versão de desenvolvimento inclui execução controlada, conforme a [seção 8 da SPEC](SPEC.md#8-segurança-e-execução). Até a homologação, use apenas pastas fictícias de teste.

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

## Comparar varreduras

Faça duas varreduras da mesma pasta no mesmo catálogo. Use os IDs das duas
rodadas, com a mais antiga primeiro.

```powershell
& $reorganizatorPython -m reorganizator comparar 1 2
& $reorganizatorPython -m reorganizator --formato csv comparar 1 2
```

Na interface, selecione a rodada mais recente em **Inventário**. Em
**Visão geral**, use **Comparar varreduras** para escolher a rodada anterior. O
resumo informa o estado de cada rodada e os totais. A comparação consulta
somente o catálogo, por caminho relativo exato, e usa os metadados
registrados. Quando as duas rodadas registram a impressão digital de
metadados NTFS de um arquivo, ela entra na comparação. Uma troca de nome
pode aparecer como um caminho novo e uma ausência. A igualdade do conteúdo
exige verificação por hash.

Um caminho novo ou ausente só é confirmado quando há registro de leitura
completa da pasta pai na rodada em que o item não apareceu. Se a pasta pai
falhou, foi excluída ou deixou de existir, a situação dos filhos fica
indeterminada. Rodadas de versões anteriores preservam seus itens. O
registro da leitura completa começa na `0.1.0.dev11`. Para estabelecer
uma base com cobertura, faça uma nova varredura. A comparação aceita duas
varreduras encerradas, inclusive quando uma delas tem estado parcial.

As duas rodadas precisam ter a mesma origem e a mesma política. Em NTFS,
também precisam da mesma identidade da pasta raiz, então uma pasta
recriada no mesmo caminho conta como outra origem. No Google Drive para
computador, o cliente troca o índice das pastas a cada reinício. Ali, a
partir da `0.1.0.dev14`, a varredura grava a conta pelo rótulo do volume,
e a comparação exige a mesma conta e o mesmo caminho. Varreduras do Drive
feitas antes dessa versão só se comparam com rodadas da mesma sessão do
cliente.

Uma varredura interrompida só é retomada com a mesma identidade de pasta.
Se o cliente do Drive reiniciar no meio dela, as pastas que faltavam ficam
como `caminho_alterado_ou_inseguro` e a rodada termina parcial. Nesse caso,
faça uma varredura nova.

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

## Revisar propostas

O analista aceita, rejeita ou corrige propostas e pode registrar uma sugestão de mudança de regra para o administrador. As propostas geradas pelas regras não mudam. Cada decisão é gravada por acréscimo no catálogo, com operador e horário.

```powershell
& $reorganizatorPython -m reorganizator revisar 1 --acao aceitar --caminho 'Clientes/00041 - Exemplo/DAS 01-2026.pdf' --caminho 'Clientes/00041 - Exemplo/DAS 02-2026.pdf'
& $reorganizatorPython -m reorganizator revisar 1 --acao rejeitar --caminho 'Clientes/00041 - Exemplo/rascunho.pdf'
& $reorganizatorPython -m reorganizator revisar 1 --acao corrigir --caminho 'Clientes/00041 - Exemplo/DAS 03-2026.pdf' --categoria fiscal.das --destino 'REVISAO/2026-03 - DAS.pdf'
& $reorganizatorPython -m reorganizator revisar 1 --acao propor_regra --caminho 'Clientes/00041 - Exemplo/DAS 03-2026.pdf' --nota 'Guias sem competência no nome'
```

`aceitar` e `rejeitar` aceitam até 1.000 caminhos por chamada. `corrigir` e `propor_regra` valem para uma proposta por vez. A correção valida a categoria na revisão de regras da classificação e o destino com as mesmas regras da simulação: nomes reservados, caracteres inválidos, travessia, caminho absoluto, segmentos longos e política de exclusões. Trocar a categoria não refaz o destino. Informe o destino junto quando necessário. A proposta de regra é só uma anotação e não altera as regras.

A última correção define a categoria e o destino efetivos. A última decisão entre aceitar, rejeitar e corrigir define o estado da revisão: `pendente`, `aceita`, `rejeitada` ou `corrigida`. `sugestoes` continua mostrando a proposta das regras.

## Simular, revisar e exportar

O plano simulado parte de uma classificação e lista as operações hipotéticas com origem, destino, bytes conhecidos, dependências, bloqueios e riscos. Nenhum comando desta seção cria, move, renomeia ou altera itens na origem ou no destino. O disco é consultado apenas por metadados, sem hidratar arquivos da nuvem.

```powershell
& $reorganizatorPython -m reorganizator simular 1
& $reorganizatorPython -m reorganizator plano 1 --situacao bloqueada --limite 30
& $reorganizatorPython -m reorganizator ajustar 1 12 --destino 'REVISAO/2026-01 - DAS.pdf'
& $reorganizatorPython -m reorganizator revalidar 1
& $reorganizatorPython -m reorganizator aprovar 1 --todas
& $reorganizatorPython -m reorganizator aprovar 1 --todas --confirmar 0123456789abcdef
& $reorganizatorPython -m reorganizator rejeitar 1 --operacoes 12,13
& $reorganizatorPython -m reorganizator exportar 1 --tipo xlsx
```

`simular` recebe o ID da classificação. Por padrão, usa propostas `alta` e `conferencia` de arquivos e grava o destino na própria raiz da origem. `--estados`, `--tipos` e `--destino` alteram esse escopo. O resultado traz o `plano_id`, que é usado pelos demais comandos. Planos de mapa TXT usam somente o catálogo e nunca ficam liberados, porque a origem não pode ser conferida.

A simulação usa a proposta efetiva. Propostas rejeitadas ficam fora. Propostas aceitas ou corrigidas entram mesmo fora dos estados escolhidos, desde que tenham destino. Revisões feitas depois de um plano não mudam esse plano. O resumo mostra `revisoes_posteriores`, e é preciso simular de novo para incluí-las. A exportação inclui a coluna `revisao_proposta`.

Bloqueios impedem a aprovação. Entre eles estão destino existente, destinos sobrepostos em semântica Windows, ancestral que é arquivo, movimentos encadeados, mudança apenas de caixa, nomes reservados, fluxos alternativos, caracteres inválidos, travessia, caminho absoluto, de dispositivo ou UNC, segmento acima de 255 e caminho completo acima de 259 unidades UTF-16. Também bloqueiam pontos de nova análise no caminho, origem alterada ou ausente e acesso incerto. Diretórios que ainda não existem aparecem como dependências virtuais.

`aprovar` sem `--confirmar` revalida o plano e mostra a prévia: selecionadas, elegíveis, bytes, impedidas e o código `revisao_plano`. Para gravar a aprovação, repita o comando com esse código. Se algo mudar entre a prévia e a confirmação, o código deixa de valer. Aprovações e rejeições valem para a impressão digital atual da operação. Um ajuste de destino, uma alteração na origem ou um novo conflito deixam a operação em `revalidacao_pendente`. As revisões são registradas por acréscimo, com operador e horário.

`exportar` grava CSV, JSON ou XLSX em `exportacoes`, dentro da pasta do catálogo. Com `--saida`, aceita um arquivo novo em pasta local com permissões privadas, fora de repositórios Git e das raízes do plano. Arquivos existentes não são substituídos. CSV e XLSX neutralizam textos iniciados por `=`, `+`, `-`, `@`, tabulação ou quebra de linha com um apóstrofo. O JSON mantém os valores originais. Componentes cobertos pela política de exclusões aparecem como `[protegido]`. Tamanhos ausentes aparecem como `desconhecido`.

## Interface gráfica

A interface PySide6 reúne o mesmo fluxo em uma janela: inventário, classificação, simulação, revisão, exportação, execução e conferência. Ela usa o mesmo catálogo da linha de comando e as mesmas regras. Só a aba **Execução** escreve no disco, pelo mesmo executor da CLI (`execucao`), em raízes autorizadas e depois da prévia com código. As outras telas não criam, movem, renomeiam nem excluem arquivos.

```powershell
& $reorganizatorPython -m reorganizator.ui
& $reorganizatorPython -m reorganizator.ui --catalogo 'C:\Dados\ReorganizatorPro'
```

Após a instalação, o atalho `reorganizator-interface` abre a mesma janela sem console. A barra superior escolhe o inventário, a classificação e o plano. O menu lateral organiza o trabalho em Análise e Organização.

Para testar o código local depois de preparar o ambiente Python, abra `Abrir-local.cmd` na raiz deste projeto. Ele inicia a interface sem console permanente e usa um catálogo separado em `%LOCALAPPDATA%\ReorganizatorPro-Dev8-Local`. A instalação anterior permanece independente.

- **Visão geral.** Mostra a próxima ação, a quantidade de propostas ainda sem decisão e os três inventários mais recentes. Selecione uma origem recente para consultar seus detalhes. Use **Comparar varreduras** para confrontar a rodada selecionada com uma anterior compatível.
- **Inventário.** Importe um mapa TXT ou inicie uma varredura. Acompanhe a fila, pause e retome a leitura, classifique os itens e consulte os totais do inventário, da classificação e do plano. O modo mapa informa apenas a estrutura de diretórios.
- **Duplicidades.** Consulte os indícios e percorra os grupos de cada tipo, em páginas de até dez grupos por tipo. Calcular hash exige uma solicitação explícita com limites de leitura. O indicador de cópias exatas na Visão geral conta grupos confirmados. Um traço indica que ainda não houve consulta nessa sessão.
- **Explorador.** Mostra a árvore atual e a proposta lado a lado, com expansão sob demanda e páginas de 200 itens. A proposta usa os destinos do plano escolhido ou, sem plano, os das regras da classificação, sem as correções do analista. A busca encontra arquivos e pastas pelo nome.
- **Classificação.** Lista propostas com filtros por estado, revisão, cliente, departamento, exercício, competência, categoria e caminho. Permite aceitar ou rejeitar a seleção, corrigir a categoria e o destino de uma proposta e propor revisão de regra. Valores corrigidos aparecem marcados. O painel inferior mostra justificativas, a proposta das regras e o histórico de revisões.
- **Simulação.** Lista as operações do plano com situação, decisão, bloqueios e riscos. Permite revalidar, aprovar ou rejeitar a seleção ou o plano inteiro, ajustar um destino e exportar CSV, JSON ou XLSX. A aprovação revalida o plano, mostra a prévia com o código `revisao_plano` e só grava após a confirmação. O histórico mostra as revisões de cada operação.
- **Execução.** Sugere, marca com motivo, aprova e rejeita exclusões pela Lixeira, aprovadas à parte das movimentações. **Prévia e execução do lote…** revalida o plano e mostra contagens por tipo, bytes, transferências entre volumes com o espaço livre, o que vai para a Lixeira, riscos, bloqueadas e o código do lote. Só executa depois da confirmação e, no espelho do Drive, da confirmação de que não há envios pendentes. Durante o lote, **Pausar** e **Cancelar o resto do lote** agem depois da operação em curso. A tabela de lotes do plano mostra estado, concluídas, bloqueadas, falhas, pendentes, revertidas e tentativas em aberto, e os detalhes trazem o manifesto, os problemas e o journal. Para o lote selecionado: retomar, cancelar, recuperar, reverter com prévia e código, registrar a sincronização com o Drive e conferir a transferência.
- **Conferência.** Confere duas pastas quaisquer ou um lote executado, lista as conferências, mostra o resumo e os itens com filtro por resultado, exporta CSV, JSON ou XLSX e sugere, no plano escolhido, a exclusão da origem já transferida.
- **Configurações.** Em **Tema**, escolha **Claro** ou **Escuro**. A troca é imediata e a preferência fica em `%LOCALAPPDATA%\ReorganizatorPro-Interface\tema.txt` para todas as sessões deste usuário do Windows. A tela mostra o catálogo e permite abrir outro. Escolhe a pasta de regras YAML e o cadastro, valida os arquivos e mostra as alterações em relação às regras padrão antes de ativá-las para a próxima classificação. Também mostra a política de exclusões. A seleção de regras e cadastro vale para a sessão.

A pausa interrompe a pasta em leitura, que volta para a fila. Fechar a janela durante a varredura ou o lote tem o mesmo efeito: o lote para depois da operação em curso e pode ser retomado. As consultas usam uma conexão de leitura separada da conexão de trabalho e continuam respondendo durante a varredura. A interface usa base de 16 px e foco visível. `Ctrl+1` a `Ctrl+7` abrem Visão geral, Explorador, Classificação, Simulação, Execução, Conferência e Configurações, nessa ordem. `Ctrl+8` abre Inventário e `Ctrl+9` abre Duplicidades. `Alt+I`, `Alt+L` e `Alt+P` levam aos seletores de inventário, classificação e plano. `F5` atualiza os dados.

## Verificar o lote

```powershell
& $reorganizatorPython -m pytest -q
& $reorganizatorPython -m ruff check .
& $reorganizatorPython -m ruff format --check .
```

## Etapa 6 — laboratório de migração

O comando `laboratorio-migracao` cria um ambiente privado em `%LOCALAPPDATA%`,
com três arquivos fictícios, origem e destino próprios e um catálogo separado.
Ele executa ou reverte somente o plano gerado para esse ambiente, em NTFS local.
Na janela principal, abra o catálogo informado em **Configurações** e selecione
uma operação em **Simulação** para consultar aprovações, migrações e reversões.

Com a CLI instalada, execute os comandos abaixo no PowerShell. Compare as
origens e destinos exibidos na prévia de aprovação e na prévia de execução
antes de confirmar cada ação.

```powershell
$lab = reorganizator laboratorio-migracao preparar | ConvertFrom-Json
$ids = $lab.itens.operacao -join ','
$lab.itens
$aprovacao = reorganizator --catalogo $lab.catalogo aprovar $lab.plano --operacoes $ids | ConvertFrom-Json
$aprovacao
reorganizator --catalogo $lab.catalogo aprovar $lab.plano --operacoes $ids --confirmar $aprovacao.revisao_plano

$previa = reorganizator laboratorio-migracao executar $lab.laboratorio $lab.plano --operacoes $ids | ConvertFrom-Json
$previa.itens
reorganizator laboratorio-migracao executar $lab.laboratorio $lab.plano --operacoes $ids --confirmar $previa.confirmacao
$registro = reorganizator laboratorio-migracao journal $lab.laboratorio | ConvertFrom-Json
$registro.itens
```

Para reverter, selecione no `journal` os IDs das execuções confirmadas. Repita
o comando com o código da prévia após conferir os caminhos.

```powershell
$execucoes = ($registro.itens | Where-Object {
    $_.acao -eq 'executar' -and $_.estado -in 'confirmada', 'recuperada'
}).id -join ','
$volta = reorganizator laboratorio-migracao reverter $lab.laboratorio --execucoes $execucoes | ConvertFrom-Json
$volta.itens
reorganizator laboratorio-migracao reverter $lab.laboratorio --execucoes $execucoes --confirmar $volta.confirmacao
```

Se houver interrupção, rode `reorganizator laboratorio-migracao recuperar $lab.laboratorio`.
A recuperação apenas confere os dois lados e registra o que encontrou. Uma
tentativa que ficou na origem exige rejeitar a aprovação anterior e aprovar
de novo antes de executar. Se o resultado for `intervencao`, consulte o
journal e confira os dois caminhos antes de qualquer correção. Um lote pode
ter resultados diferentes por arquivo. A saída JSON informa cada estado e a
CLI retorna código 1 quando uma tentativa não foi concluída.

A etapa valida a renomeação local sem substituição e registra a integridade por
identidade e SHA-256.

### Laboratório no Google Drive para computador

`preparar --drive "<pasta autorizada>"` cria a subpasta
`ReorganizatorLab-<id>`, com `origem` e `destino`, dentro de uma pasta
fictícia autorizada da unidade virtual. O catálogo, a trava e o cadastro
continuam em `%LOCALAPPDATA%`, em NTFS. O comando recusa pastas fora do
volume do Drive. Esse volume é reconhecido como FAT32 com armazenamento
remoto e sem vínculos físicos.

O Drive informa zero vínculos por arquivo. Esse valor só é aceito quando o
volume do próprio handle não oferece vínculos físicos. Fora dele continua
valendo exatamente um vínculo. A varredura padrão no Drive não grava impressão
digital. Só a varredura do laboratório grava, porque ele mesmo criou os
arquivos.

O journal mostra `sincronizacao` como `pendente` até o operador conferir o site
do Drive. Depois da conferência, registre o resultado até um ponto do journal.

```powershell
$lab = reorganizator laboratorio-migracao preparar --drive "H:\Meu Drive\Pasta de teste" | ConvertFrom-Json
# aprovar, executar e reverter como acima; depois de conferir o site:
reorganizator laboratorio-migracao conferir-sincronizacao $lab.laboratorio --resultado confirmada
```

`--ate <seq>` limita a conferência às entradas até esse ponto. `divergente`
registra o que não apareceu como esperado. A liberação de migração real
continua condicionada a backup independente e a autorização expressa. [Microsoft — renomeação com handle de diretório](https://learn.microsoft.com/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_rename_information)

O [roadmap](ROADMAP.md) registra a validação e os próximos marcos, incluindo a homologação no provedor, a homologação visual da interface e o instalador Windows.

## Etapa 7 — testes e homologação

A [matriz de homologação](HOMOLOGACAO.md) apresenta os cenários, os comandos
para repetir a medição em NTFS e o roteiro para validar o Google Drive virtual.

## Etapa 8 — distribuição

O instalador Windows x64 traz o aplicativo congelado com PyInstaller em modo
`onedir`, sem exigir Python na estação. Ele instala só para o usuário, sem
elevação, em `%LOCALAPPDATA%\Programs\Reorganizator Pro`, com atalhos para a
interface, o [manual](MANUAL.md) e as licenças. O pacote de desenvolvimento
0.2 inclui execução controlada para homologação com dados fictícios.
O comando `laboratorio-migracao` fica fora do pacote.

Para gerar o instalador, é preciso o Python 3.14 x64 (`py -V:3.14`) e o
Inno Setup 6 (`ISCC.exe`):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\empacotar.ps1
```

O script recria `build\venv-dist` com as versões de
[packaging/requisitos-empacotamento.txt](packaging/requisitos-empacotamento.txt),
gera o executável, converte o manual em HTML, confere a origem, a versão e a
licença de cada componente (`scripts\componentes.py`) e compila o instalador
em `build\instalador`, com o arquivo `.sha256` ao lado. A conferência reprova
qualquer arquivo sem origem conhecida ou dependência com versão ou licença
fora da tabela revisada.

Para verificar o DIST-01, rode na máquina de destino, sem Python:

```powershell
powershell -ExecutionPolicy Bypass -File .\verificar_instalacao.ps1 -Instalador .\ReorganizatorPro-<versão>-instalador.exe
```

O roteiro instala, confere arquivos, atalhos, registro e licenças, percorre
varredura, relatório, classificação, revisão, simulação, aprovação e
exportação XLSX em uma pasta fictícia de `%TEMP%`, abre e fecha a interface
e desinstala. `scripts\testar_maquina_limpa.ps1` faz o mesmo no Windows
Sandbox, que precisa estar habilitado.
