# Etapa 7 — homologação do Reorganizator Pro

A validação local usa Windows 11 Pro x64, 6 núcleos e 12 processadores lógicos,
32 GB de RAM, SSD NVMe com NTFS, Python 3.14.4, SQLite 3.50.4 e PySide6 6.12.1.
As massas e os catálogos são fictícios e ficam fora do Git.

| Critério da SPEC | Evidência local | Homologação pendente |
|---|---|---|
| INV-01 | Importação de CP1252, UTF-8, BOM e OEM. Mapa com 14 níveis e raiz textual em unidade fictícia. Recuo inválido reverte a importação. | |
| INV-02 | Fotografias de conteúdo e metadados e interceptação de operações de escrita e leitura de conteúdo nos fluxos de varredura, simulação, revisão e exportação. | Varredura de metadados repetida no volume virtual. Simulação nesse volume ainda pendente. |
| INV-03 | Catálogo reaberto após interrupção, pausa e retomada sem duplicidade. A comparação de rodadas conclui ausência somente com leitura completa do pai. Falha parcial e falta de evidência em catálogo anterior geram estado indeterminado. | Desconexão do provedor real. |
| SEG-01 | Exclusões e ACLs do Windows, junção sem travessia e teste com atributos simulados de arquivo remoto, sob demanda e de localidade incerta. Referências nativas e atalhos entram como tipos próprios, sem abertura direta. | Varredura em pasta autorizada confirmou a exclusão e o atalho. Atributos dos itens somente on-line e das referências nativas ainda pendentes. |
| CLS-01 e CLS-02 | Zeros preservados, identidade vinculada, conflitos separados para revisão, competências de calendário, retificações, recálculos, parcelas e décimo terceiro. | Aceite de usabilidade do fluxo de revisão de propostas. |
| DUP-01 | Igualdade exata exige dois hashes verificados. A varredura padrão não abre conteúdo e o hash ignora vínculos ou localidade não confirmada. | |
| SIM-01 | Destino existente, colisão de caixa, travessia, nomes reservados, cadeia, ciclos e caminhos longos. Mudanças invalidam a aprovação. | Limites efetivos de nome e caminho do provedor. |
| EXP-01 | CSV, JSON e XLSX verificados. Testes de campos conhecidos, proteção de nomes, fórmulas neutralizadas e recusa de sobrescrita. | |
| UI-01 | A medição usa as conexões Qt de produção durante a varredura dos arquivos. A janela, o teclado e a ação de comparação no Painel foram verificados com catálogo fictício. O operador aprovou a comparação na interface. | Leitor de tela. |
| MIG-01 | Laboratório NTFS com colisão na renomeação, interrupções antes e depois da operação, recuperação e reversão sem sobrescrever. Laboratório no Drive de teste com três movimentos, reversão recusada com origem ocupada e duas reversões. A nuvem conferida pela API do Drive bateu com o disco e o journal, e a sincronização foi registrada como `confirmada`. | Itens somente on-line, referências nativas e desconexão em ambiente isolado. A aplicação em dados reais depende de homologação específica e liberação expressa. |
| DIST-01 | Pacote Python testado em ambiente virtual limpo. | Instalador Windows x64, máquina limpa e licenças fazem parte da etapa 8. |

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
4. Usar o teclado e o Narrador para selecionar a rodada anterior, ler o
   resumo e voltar ao Painel. Depois, classificar, ajustar uma proposta,
   simular e exportar com massa fictícia. Conferir rótulos, foco e acesso
   ao fim de cada aba em 100% e 200%. Registrar versão, escala, passos e
   resultado, usando apenas nomes de teste.
