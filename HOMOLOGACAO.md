# Etapa 7 — homologação do Reorganizator Pro

A validação local usa Windows 11 Pro x64, 6 núcleos e 12 processadores lógicos,
32 GB de RAM, SSD NVMe com NTFS, Python 3.14.4, SQLite 3.50.4 e PySide6 6.12.1.
As massas e os catálogos são fictícios e ficam fora do Git.

| Critério da SPEC | Evidência local | Homologação pendente |
|---|---|---|
| INV-01 | Importação de CP1252, UTF-8, BOM e OEM. Mapa com 14 níveis e raiz textual em unidade fictícia. Recuo inválido reverte a importação. | |
| INV-02 | Fotografias de conteúdo e metadados e interceptação de operações de escrita e leitura de conteúdo nos fluxos de varredura, simulação, revisão e exportação. | Varredura de metadados repetida no volume virtual. Simulação nesse volume ainda pendente. |
| INV-03 | Catálogo reaberto após interrupção, pausa e retomada sem duplicidade. A comparação de rodadas conclui ausência somente com leitura completa do pai. Falha parcial e falta de evidência em catálogo anterior geram estado indeterminado. No Drive real, com o cliente bloqueado no firewall, a retomada e uma varredura nova terminaram sem erros, e a mudança feita na nuvem durante a queda apareceu como caminho novo depois da reconexão. Com o cliente fechado no meio da varredura, a retomada terminou parcial com as pastas da fila como `indisponivel`. Depois de um reinício do cliente, a retomada não segue com a identidade trocada, e a comparação entre sessões usa a conta do volume. | Nenhuma para a `0.1.0`. |
| SEG-01 | Exclusões e ACLs do Windows, junção sem travessia e teste com atributos simulados de arquivo remoto, sob demanda e de localidade incerta. Referências nativas e atalhos entram como tipos próprios, sem abertura direta. No Drive real, um arquivo de 6 MB somente on-line continuou sem cópia local depois da varredura, e Documento e Planilha Google entraram como `referencia_nativa`, sem tamanho. O atalho do próprio Google Drive aparece no Windows como arquivo comum, com o nome e o tamanho do original, e entra como `arquivo`. | Decidir como reconhecer atalhos do Drive. O Windows não oferece nenhum sinal para isso. |
| CLS-01 e CLS-02 | Zeros preservados, identidade vinculada, conflitos separados para revisão, competências de calendário, retificações, recálculos, parcelas e décimo terceiro. | Aceite de usabilidade do fluxo de revisão de propostas. |
| DUP-01 | Igualdade exata exige dois hashes verificados. A varredura padrão não abre conteúdo e o hash ignora vínculos ou localidade não confirmada. | |
| SIM-01 | Destino existente, colisão de caixa, travessia, nomes reservados, cadeia, ciclos e caminhos longos. Mudanças invalidam a aprovação. | Limites efetivos de nome e caminho do provedor. |
| EXP-01 | CSV, JSON e XLSX verificados. Testes de campos conhecidos, proteção de nomes, fórmulas neutralizadas e recusa de sobrescrita. | |
| UI-01 | A medição usa as conexões Qt de produção durante a varredura dos arquivos. A janela, o teclado e a ação de comparação no Painel foram verificados com catálogo fictício. O operador aprovou a comparação na interface. Com o Narrador ativo, a 100% e 200%, todas as paradas de Tab das cinco abas expõem nome e papel. A comparação foi feita só pelo teclado, e o foco volta ao botão de origem. | Nenhuma. O operador dispensou o aceite ouvindo o Narrador. |
| MIG-01 | Laboratório NTFS com colisão na renomeação, interrupções antes e depois da operação, recuperação e reversão sem sobrescrever. Laboratório no Drive de teste com três movimentos, reversão recusada com origem ocupada e duas reversões. A nuvem conferida pela API do Drive bateu com o disco e o journal, e a sincronização foi registrada como `confirmada`. | Movimentação de itens somente on-line, referências nativas e atalhos, e desconexão durante uma execução. A varredura comum no Drive não grava impressão digital, então esses itens não chegam a um plano executável. A aplicação em dados reais depende de homologação específica e liberação expressa. Por decisão do operador em 2 de dezembro de 2026, esses itens ficam para a liberação da migração, fora da `0.1.0`. |
| DIST-01 | Instalador `0.1.0rc1` gerado com conferência de componentes e licenças. O roteiro `verificar_instalacao.ps1` aprovou 21 verificações na estação de desenvolvimento: instalação, CLI, fluxo até a exportação, interface, origem intacta e desinstalação. | Execução do mesmo roteiro em máquina limpa (Windows Sandbox ou outro computador). Revisão das atribuições de terceiros embutidas nas DLLs do Qt antes de publicar. |

## Como repetir a validação local

Instale o projeto com as dependências de desenvolvimento indicadas no
[README](README.md#executar-no-powershell). Rode a suíte com uma conta Windows
sem elevação para que os testes de negação de acesso avaliem o token usado
pela aplicação.

~~~powershell
& $reorganizatorPython -m pytest -q
& $reorganizatorPython -m ruff check .
& $reorganizatorPython -m ruff format --check .

$pasta = Join-Path $env:LOCALAPPDATA ("ReorganizatorQA-" + [guid]::NewGuid())
& $reorganizatorPython scripts/homologar_varredura.py --pasta $pasta
~~~

O script exige uma pasta nova em NTFS local, com diretório pai existente. Cria
299.700 arquivos pequenos e 300 pastas. Na reta final da varredura, mede 30
respostas de cada consulta de até 200 itens, sem abrir uma janela. A amostra
inclui a fila do leitor Qt e o retorno ao laço de eventos. O script solicita
pausa, retoma na mesma execução e confere o total, os bytes e a integridade
SQLite. A saída JSON contém tempos e contagens. O código de saída é 1 se alguma
meta falhar. Os dados gerados ficam na pasta indicada.

A janela foi inspecionada no backend Windows do Qt, em tela de 1920 × 1080, com
fatores de escala 1 e 2 aplicados apenas ao processo. As cinco abas receberam
áreas roláveis. Os seletores ficam em duas linhas e exibem o valor completo
ao passar o mouse. Os atalhos de aba, o foco nos seletores e a rolagem com
Page Down foram testados. Em 200%, algumas abas também usam rolagem horizontal.

## Resultado em 2 de dezembro de 2026

A suíte executada sem elevação aprovou 83 testes. Ruff aprovou lint e
formatação. A medição começou com 271.029 itens observados e a varredura
terminou com 300.000 itens, sem fila ou erros. A preparação levou 109,62 s,
e o ciclo de varredura, pausa e retomada levou 45,33 s.

| Consulta durante a varredura | p95 | Máximo |
|---|---:|---:|
| Árvore de pastas | 36,32 ms | 36,77 ms |
| Árvore de arquivos | 38,57 ms | 40,89 ms |
| Tabela de busca | 13,18 ms | 20,97 ms |

A pausa foi confirmada em 183,09 ms, com 18 pastas ainda na fila. Foram
atingidas as metas de p95 até 500 ms e pausa até 1 s. O percentil 95 é
o tempo abaixo do qual ficaram aproximadamente 95% das respostas na amostra.
A medição usa arquivos regulares sintéticos em dois níveis e cobre consultas
do inventário. A regressão em massa reduzida cobre revisão, classificação,
simulação e exportação. A performance no volume virtual segue pendente.

O pacote Python `0.1.0.dev10` foi instalado em ambiente virtual isolado.
O smoke passou pela CLI, exportação XLSX, janela Qt e laboratório com três
movimentos e três reversões. A conferência SQLite confirmou esquema 6,
integridade e chaves estrangeiras. SHA-256 do wheel
`82284c9ba87b8f7a6710a55459aed3a0516c536b8b37e836ecf1ec0b1f0bec94`.

## Evidência no Google Drive para computador

A pasta fictícia criada para a homologação foi varrida com o cliente
134.0.1.0, em unidade virtual apresentada ao Windows como FAT32. Em execução
sem elevação, o inventário terminou como completo, sem erros, com três
arquivos, um atalho .url e uma pasta. A política omitiu um ramo e o catálogo
guardou somente a contagem. O teste interceptou as aberturas realizadas pelo
adaptador e confirmou a ausência de pedidos de leitura de conteúdo ou
escrita na pasta. Caminhos, tamanhos, datas de modificação e atributos
coincidiram antes e depois. O catálogo ficou íntegro em NTFS.

Os itens observados tinham disponibilidade desconhecida para o aplicativo e
ficaram sem impressão digital. Os casos de arquivo comprovadamente somente
on-line, referências nativas, atalhos nativos e desconexão controlada
seguem para um ambiente isolado. A renomeação e a reversão foram testadas
no laboratório NTFS.

## Movimentação no Drive de teste · 2 de dezembro de 2026

Cliente 134.0.1.0. A unidade virtual se apresenta ao Windows como FAT32,
com armazenamento remoto e sem vínculos físicos. Ela informa zero vínculos por
arquivo. Uma sondagem anterior confirmou estes pontos na mesma pasta: a
renomeação pelo próprio handle, sem cópia; a recusa `win32_183` quando o
destino estava ocupado; a identidade e o SHA-256 estáveis depois de 30
segundos; e a reversão.

O laboratório da versão `0.1.0.dev12` rodou pela CLI com
`preparar --drive` na pasta fictícia autorizada. A subpasta foi
`ReorganizatorLab-9a02e4df439e412180a75062f9dab5ad`. O catálogo ficou em
NTFS local.

| Passo | Resultado |
|---|---|
| Aprovação do plano no catálogo do laboratório | 3 operações elegíveis, revalidadas pela impressão digital no Drive |
| Execução das 3 operações | 3 `confirmada`. Origem ausente e SHA-256 igual no destino, também depois de 30 s |
| Reversão com a origem ocupada por outro arquivo | `bloqueada`. O ocupante e o arquivo no destino ficaram intactos |
| Reversão de 2 execuções | 2 `confirmada`. SHA-256 igual na origem e destino livre, também depois de 30 s |
| Recuperação | Nenhuma tentativa pendente |
| Journal | 5 entradas `confirmada`, com sincronização `pendente` |

Estado esperado no site: `origem/00041 - EXEMPLO/FISCAL` com
`01-2026 - DAS.pdf` e `03-2026 - DAS.pdf`, e `destino/Conferência` com
`02-2026 - DAS.pdf`. O arquivo ocupante criado no teste foi removido e pode
aparecer na lixeira. Os PDFs são textos fictícios, então o site não
consegue visualizá-los.

### Conferência da nuvem

Com a autorização do operador, a nuvem foi conferida pela API do Google Drive
na conta da pasta autorizada, em vez da tela do site.

| Verificação | Resultado |
|---|---|
| `origem/00041 - EXEMPLO/FISCAL` | `01-2026 - DAS.pdf` e `03-2026 - DAS.pdf`, 22 bytes cada |
| `destino/Conferência` | `02-2026 - DAS.pdf`, 22 bytes |
| Conteúdo baixado da nuvem | SHA-256 igual ao do disco e ao do journal nos três arquivos |
| Lixeira da pasta autorizada | Vazia. O ocupante do teste nunca chegou à nuvem: o cliente o registrou só localmente e o descartou antes do envio |
| Fila de envio do cliente | Vazia |
| Sondagem anterior | `origem/01-2026 - DAS ficticio.txt` e `destino/ocupado.txt` na nuvem, iguais ao disco |

O registro `conferir-sincronizacao --resultado confirmada --ate 5` gerou a
conferência 1. As 5 entradas do journal passaram para sincronização
`confirmada`. Com isso o item 2, de movimentação no Drive de teste, está
encerrado.

Suíte: 95 testes aprovados com token administrativo filtrado. Ruff aprovou
lint e formatação. A suíte simula o volume do Drive em NTFS temporário e
testa os seguintes pontos: zero vínculos aceitos só no volume do Drive,
recusa de pasta fora dele, troca da subpasta do laboratório, e situação
pendente, confirmada e divergente da sincronização.

## Aceite da comparação de varreduras · 2 de dezembro de 2026

O proprietário, único operador do aplicativo, confirmou o teste na
interface da versão `0.1.0.dev11`, comparando a varredura 2 com a 1 do
catálogo fictício. O aceite encerra o item 1, de inventário e interface.
A verificação com o Narrador permanece pendente na matriz de homologação.

## Drive: itens só na nuvem, nativos e queda da conexão · 2 de dezembro de 2026

Cliente 134.0.1.0, conta da pasta autorizada. A pasta isolada
`Homologacao externa 2026-12-02 e7c41a` foi criada pela API do Drive
dentro da pasta fictícia 7-4F2C, e só ela foi varrida. Os itens da nuvem
também vieram da API, sem passar pelo computador. O catálogo ficou em NTFS
local, e cada varredura rodou pela CLI com token administrativo filtrado.

Para saber se houve download, a sonda leu uma cópia do banco de metadados do
cliente. Um item com conteúdo em cache tem a marca `content-entry`. O registro
do cliente mostra cada pedido `alt=media`. A sonda lista a pasta pela API do
Windows, sem abrir arquivos.

| Item | Windows | Catálogo | Cópia local |
|---|---|---|---|
| `Documento ficticio.gdoc` e `Planilha ficticia.gsheet` | `0x80`, 199 bytes | `referencia_nativa`, sem tamanho | Nenhuma |
| `nuvem-grande-2 ficticio.bin`, 6 MB, criado na nuvem | `0x80` | `arquivo`, disponibilidade `desconhecida`, sem impressão digital | Nenhuma depois da varredura 3, nem 1 min depois |
| TXT pequenos criados na nuvem | `0x80` | `arquivo`, `desconhecida` | Sim. Ver a nota abaixo |
| `local-01 ficticio.txt`, gravado pelo computador | `0x80` | `arquivo`, `desconhecida` | Sim, por ter sido gravado localmente |

O cliente não expõe ao Windows nenhum atributo de item somente on-line,
sob demanda ou off-line. Todos os itens aparecem como `0x80`, normal. Por
isso o aplicativo registra a disponibilidade como `desconhecida`, e a regra
correta é a já adotada: não abrir conteúdo fora do laboratório. A varredura
lê só metadados e não provocou nenhum download.

Nota sobre os downloads observados: o `ls -la` do Git Bash, usado para
conferir a pasta, lê o início dos arquivos num volume FAT32 para decidir o
bit de execução. Isso baixou os TXT e o primeiro arquivo de 6 MB. O download
deste começou seis segundos antes da primeira varredura. A prova foi refeita
com o segundo arquivo de 6 MB, sem `ls` no volume. Nas próximas
homologações, a pasta do Drive só deve ser listada pela sonda ou pelo
aplicativo.

### Queda da conexão

A queda foi simulada por uma regra temporária de saída no Firewall do
Windows, só para o `GoogleDriveFS.exe`, das 16:53:48 às 16:55:19 UTC. A
regra foi removida ao fim.

| Passo | Resultado |
|---|---|
| Varredura 4 iniciada antes da queda, lendo só a raiz | `em_andamento`, 2 pastas na fila |
| Arquivo criado na nuvem durante a queda | Não chegou a H: em 60 s. Ler o arquivo somente on-line falhou na hora com `OSError 22` |
| Retomada da varredura 4 durante a queda | `completo`, 11 itens, sem erros |
| Varredura 5 durante a queda | `completo`, 11 itens, sem erros |
| Reconexão | O arquivo criado durante a queda apareceu em cerca de 15 s |
| Varredura 6 e comparação 5 → 6 | 1 caminho novo confirmado e 11 sem diferenças |
| Comparação 3 → 6 | 2 novos confirmados (as pastas na raiz) e 3 só vistos na recente, sem confirmação na base, porque a base nunca listou as subpastas |

Durante a queda, o aplicativo trabalha com a visão local do cliente e
não tem como saber que ela está defasada. A comparação depois da reconexão
corrige a diferença. Para dados reais, a varredura deve ser feita com o
cliente conectado e sem fila de envio.

A tentativa de leitura durante a queda criou um registro de cache vazio,
às 16:55:01. A varredura não lê conteúdo.

### Atalho do Google Drive

O operador criou pelo site, na `pasta-b`, um atalho para
`nuvem-01 ficticio.txt`. A API do Drive confirmou o tipo
`application/vnd.google-apps.shortcut` apontando para o original.

| Verificação | Original | Atalho em `pasta-b` |
|---|---|---|
| Nome no Windows | `nuvem-01 ficticio.txt` | `nuvem-01 ficticio.txt`, sem `.gshortcut` nem `.lnk` |
| Atributos e tamanho | `0x80`, 87 bytes | `0x80`, 87 bytes, sem ponto de reanálise |
| Data de modificação | 15:19:00.191 UTC | Igual à do original |
| Índice do arquivo no volume | `0x156` | `0x207` |
| Catálogo, varredura 7 | `arquivo` | `arquivo` |
| Cópia local depois da varredura | Já existia | Nenhuma |

A varredura 7 terminou completa, sem erros, com 13 itens. A comparação
6 → 7 apontou um caminho novo confirmado, que é o atalho.

Limitação: o aplicativo não consegue distinguir um atalho do Drive de um
arquivo comum. O Windows mostra o atalho com o nome, o tamanho, os
atributos e a data do original, e só o índice do arquivo é diferente. Por
isso o inventário conta o atalho como arquivo e soma o tamanho dele aos
bytes conhecidos. Ele também pode aparecer como homônimo ou como família de
versões. A varredura não abre o atalho e não baixa conteúdo. Uma varredura
comum no Drive não grava impressão digital, e a execução de movimentos só
existe no laboratório. O laboratório no Drive grava impressão digital, então
um atalho colocado à mão na pasta do laboratório seria tratado como arquivo.
Reconhecer o atalho exigiria consultar a API do Drive ou o banco interno do
cliente, que não é documentado.

Decisão do operador em 2 de dezembro de 2026: a `0.1.0` sai com essa
limitação registrada. O reconhecimento do atalho fica para uma versão
posterior.

## Encerramento do cliente do Drive · 2 de dezembro de 2026

Versão `0.1.0.dev14`, cliente 134.0.1.0, mesma pasta isolada e catálogo
privado em NTFS. O operador autorizou fechar o cliente, que desmonta as três
contas. Antes de cada fechamento, a janela do cliente mostrava
**Atualizado**. O fechamento foi pelo menu **Sair**, e a reabertura pelo
atalho do menu Iniciar, no mesmo nível de privilégio da instância anterior.

| Passo | Resultado |
|---|---|
| Varredura 8 só na raiz | `em_andamento`, 9 itens, 2 pastas na fila |
| Cliente fechado às 21:47:54 UTC | G:, H: e I: desmontadas |
| Retomada da 8 com a unidade desmontada | `parcial`, 2 pastas `indisponivel`, nenhuma pendente |
| Catálogo | `integrity_check` e `foreign_key_check` aprovados |
| Cliente reaberto às 21:48:33 e varredura 9 | `completo`, 13 itens, sem erros |
| Comparações 8 → 9 e 7 → 9 | Recusadas: a identidade da pasta raiz mudou |

Identidade da pasta isolada nas varreduras:

| Varreduras | Sessão do cliente | Identidade |
|---|---|---|
| 1 a 7 | Iniciada às 16:11 | `428019990:0:338` |
| 8 | Reiniciada sozinha às 20:11 | `428019990:0:18822` |
| 9 | Reaberta no teste às 21:48 | `428019990:0:331` |

O cliente troca o índice de arquivo a cada reinício, e as contas G:, H: e I:
têm o mesmo número de série de volume. A partir da `0.1.0.dev14` (migração
009), cada varredura no Drive grava a conta pelo rótulo do volume, e a
comparação no Drive exige a mesma conta, o mesmo caminho e a mesma política.
Retomada, simulação e laboratório continuam exigindo a identidade original.

Depois da correção:

| Passo | Resultado |
|---|---|
| Varredura 10 | `completo`, 13 itens, conta gravada |
| Varredura 11 só na raiz | `em_andamento`, 2 pastas na fila |
| Cliente fechado e reaberto às 21:54 | Unidades de volta em 4 s |
| Retomada da 11 | `parcial`, 2 pastas `caminho_alterado_ou_inseguro` |
| Varredura 12 e comparação 10 → 12 | `completo`, 13 itens sem diferenças |
| Comparação 9 → 12 | Recusada: a 9 é anterior à migração e não tem a conta |

Limitação: no Drive, uma pasta apagada e recriada no mesmo caminho da mesma
conta é comparada como a mesma origem. A comparação só lê o catálogo e
trabalha por caminho, então o resultado mostra as diferenças de caminho.

## Narrador · 2 de dezembro de 2026

A interface `0.1.0.dev13` rodou sem elevação sobre o catálogo fictício da
pasta isolada, com o Narrador do Windows ativo. A navegação foi só pelo
teclado. Em cada parada, a UI Automation foi lida para conferir o nome, o
papel, o valor e o estado entregues ao Narrador. A fala em si não foi ouvida
na sessão automatizada.

- **Cinco abas, a 100% e 200%.** Ctrl+1 a Ctrl+5 chegam a cada aba, e o Tab
  percorre cada página até o fim e volta ao início. Botões, filtros, campos,
  árvores e tabelas têm nome. As caixas de combinação também expõem o valor
  atual.
- **Comparação pelo teclado.** O botão anuncia "Comparar varreduras…" com a
  dica da ação. O diálogo abre com foco na lista, nomeada pela própria
  instrução e com o valor `5 · Completo · …`. As setas escolheram a varredura
  3. O resumo expõe o texto inteiro, com os mesmos números da CLI, e abre com
  o foco em OK.
- **Defeito corrigido: foco perdido após a tarefa.** O botão fica desativado
  durante a tarefa, e o Qt levava o foco para a barra de abas. Ao fechar o
  resumo, o foco ficava em "Painel". Agora o foco volta ao controle que
  iniciou a tarefa. Isso não acontece se o usuário tiver ido para outro
  controle durante a espera.
- **Defeito corrigido: grupo sem nome.** Quando uma área rolável, tabela ou
  caixa de texto recebia o foco, o Qt marcava também o viewport interno, que
  não tinha nome. O Narrador poderia anunciar apenas "grupo". Os viewports
  herdam o nome do controle. Depois da correção, nenhuma parada das cinco
  abas em 200% tem viewport sem nome.
- **Aceite ouvindo o Narrador dispensado.** O operador decidiu, em 2 de
  dezembro de 2026, não fazer esse aceite. A verificação pela UI Automation
  fica como evidência de acessibilidade da `0.1.0`. O ícone do resumo
  aparece como imagem sem nome, comportamento padrão da caixa de mensagem
  do Qt.

Suíte: 97 testes aprovados com token administrativo filtrado. Ruff aprovou
lint e formatação. Os testes novos cobrem a volta do foco, a preservação do
foco escolhido pelo usuário e os nomes dos viewports.

## Roteiro de homologação externa

1. Em uma pasta fictícia isolada e autorizada no Google Drive para computador,
   preparar arquivos disponíveis localmente, somente on-line, referências
   nativas e atalhos. Registrar a versão do cliente, o modo de sincronização e
   o estado de cada tipo antes da varredura.
2. Usar catálogo privado em NTFS, separado da origem. Varrer somente a pasta
   fictícia. Conferir contagens, tipos, disponibilidade, erros agregados e se
   os itens somente on-line permaneceram sem download. Repetir em condição de
   desconexão controlada e registrar o comportamento na retomada.
3. Com o operador e em catálogo fictício, varrer uma pasta local contendo
   três arquivos. Preservar um, substituir o conteúdo de outro por um
   texto de tamanho diferente, remover o terceiro e adicionar um novo.
   Varrer novamente, selecionar a segunda rodada e usar **Painel →
   Comparar varreduras**. Esperar um caminho novo, uma ausência
   confirmada, um item com metadados alterados e um sem diferenças.
4. Usar só o teclado para selecionar a rodada anterior, ler o
   resumo e voltar ao Painel. Depois, classificar, ajustar uma proposta,
   simular e exportar com massa fictícia. Conferir rótulos, foco e acesso
   ao fim de cada aba em 100% e 200%. Registrar versão, escala, passos e
   resultado, usando apenas nomes de teste.

## Distribuição · 2 de dezembro de 2026

O instalador `ReorganizatorPro-0.1.0rc1-instalador.exe` (31,5 MB, 110 MB
instalado) foi gerado por `scripts\empacotar.ps1` com PyInstaller 6.19.0 e
Inno Setup 6. A conferência de componentes atribuiu os 777 módulos, DLLs e
arquivos de dados a 14 componentes com versão e licença revisadas. Nenhum
arquivo ficou sem origem. O laboratório de migração e as ferramentas de
build ficaram fora do pacote.

Instalador do commit `1570b68`, SHA-256
`4787f8ce95463fa87c36a02a011a4122c033f4406f524c487de46a69b06bf755`.

O roteiro `scripts\verificar_instalacao.ps1` rodou no Windows PowerShell 5.1
desta estação, que tem Python e VC++ instalados. Por isso a execução não
substitui a máquina limpa. Resultado: 21 de 21 verificações aprovadas.

| Verificação | Resultado |
|---|---|
| Instalação silenciosa por usuário, sem elevação | Código 0. Arquivos, três atalhos e registro de desinstalação com a versão. |
| Licenças | `licencas\componentes.json` com 14 componentes, textos LGPL-3.0 e GPL-3.0. |
| Linha de comando | `--versao` igual ao instalador. `laboratorio-migracao` recusado com código 2. |
| Fluxo | Varredura completa, relatório, classificação com cadastro fictício, aceite de proposta, simulação com 3 operações, aprovação com prévia e exportação XLSX. |
| Origem | Nomes, tamanhos, datas, atributos e SHA-256 iguais antes e depois. |
| Interface | Janela "Reorganizator Pro 0.1.0rc1" aberta com o catálogo do teste e fechada com código 0. |
| Desinstalação | Programa, atalhos e registro removidos. Catálogo do usuário preservado. |

Na primeira execução, a varredura do executável falhou com
`ModuleNotFoundError: win32timezone`. O `pywintypes` importa esse módulo
por código C ao converter datas, e o PyInstaller não o detecta. O spec passou
a declará-lo, e a segunda execução aprovou todas as verificações.

**Pendente para fechar o DIST-01.** Rodar o mesmo roteiro em máquina limpa.
`scripts\testar_maquina_limpa.ps1` faz isso no Windows Sandbox, sem rede,
mas o recurso está desabilitado nesta estação e habilitá-lo exige
administrador e reinício. Antes de publicar, revisar também as atribuições
de terceiros embutidas nas DLLs do Qt, hoje indicadas por link no
`licencas\LEIA-ME.md`. O executável não tem assinatura digital, e o
SmartScreen avisa na primeira execução.
