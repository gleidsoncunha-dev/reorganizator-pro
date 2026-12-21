# Reorganizator Pro — especificação técnica

**Versão documental 0.2 · 3 de dezembro de 2026 · execução em pastas reais proposta para implementação**

Requisitos em [PRD.md](PRD.md), evidência em [DIAGNOSTICO.md](DIAGNOSTICO.md) e taxonomia inicial em [PLANO_CLASSIFICACAO.md](PLANO_CLASSIFICACAO.md).

**Mudança de escopo na versão documental 0.2.** O aplicativo deixa de ser apenas inventário e simulação. Ele passa a executar a reorganização aprovada em qualquer pasta local do computador que o operador autorizar, inclusive pastas espelhadas pelo Google Drive para computador. A execução cria pastas, move e renomeia arquivos e pastas, envia à Lixeira do Windows o que o plano aprovado manda excluir e confere, ao final, se tudo chegou ao destino. O modo streaming do Google Drive deixou de ser o caso de uso do operador e fica só para leitura. As regras da execução estão na [seção 8](#8-segurança-e-execução) e os critérios de aceite na [seção 9](#9-homologação-e-critérios-verificáveis). A versão do produto que entrega a execução é a `0.2.0`. A `0.1.0` continua somente leitura.

## 1. Plataforma e decisões

| Camada |Escolha | Motivo |
|---|---|---|
| Plataforma | Aplicativo local para Windows x64 com Python 3.14 em ambiente virtual | O Drive é montado no Windows e o Python 3.14 x64 já está disponível nesta estação. Fixar versões compatíveis no primeiro pacote validado. [Qt for Python no PyPI](https://pypi.org/project/PySide6/) |
| Interface | PySide6 com Qt Widgets, `QTreeView`, `QTableView` e modelos que buscam dados em páginas | Suporta árvores, tabelas e processamento de grandes listas no padrão nativo do Windows. [QAbstractItemModel](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QAbstractItemModel.html) |
| Inventário | `os.scandir`, `pathlib`, adaptador Windows e importador de mapa | Usa metadados para a leitura inicial e concentra regras do volume e do provedor. [Python — interfaces do sistema operacional](https://docs.python.org/3.14/library/os.html) |
| Persistência | SQLite local via `sqlite3`, SQL parametrizado e migrações numeradas | Um escritor em lotes e leitores independentes atendem ao fluxo inicial. Usar WAL somente em volume local e com SQLite corrigido. SQLAlchemy pode ser reconsiderado se surgirem múltiplos backends ou manutenção relevante do mapeamento. [SQLite — WAL](https://www.sqlite.org/wal.html) |
| Configuração | YAML com PyYAML em modo seguro e modelos Pydantic para validação | Regras editáveis, campos verificáveis, versões e mensagens compreensíveis. |
| Execução | Primitivas Win32 por `ctypes`/pywin32: renomeação por handle sem substituição (`FILE_RENAME_INFO` sem `ReplaceIfExists`), criação de diretório, cópia sem sobrescrita (`CopyFileExW` com `COPY_FILE_FAIL_IF_EXISTS`) e envio à Lixeira por `IFileOperation` com `FOFX_RECYCLEONDELETE` | Reaproveita o executor homologado no laboratório (etapa 6). Nenhuma primitiva substitui destino existente nem apaga em definitivo. [Microsoft — FILE_RENAME_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_rename_info) · [Microsoft — IFileOperation](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nn-shobjidl_core-ifileoperation) |
| Relatórios e qualidade | `csv`, `json`, `openpyxl` em modo de escrita incremental, pytest e Ruff | Exportação local em lote e testes repetíveis em árvores fictícias. |
| Distribuição | PyInstaller em modo `onedir` como primeira opção, em Windows x64 | Permite inspecionar os componentes e validar instalação em uma máquina limpa. Comparar com `pyside6-deploy` se houver incompatibilidade de empacotamento. Verificar obrigações de distribuição do Qt antes de publicar. [PyInstaller](https://pyinstaller.org/en/stable/) · [Qt for Python](https://doc.qt.io/qtforpython-6/) |

A arquitetura local evita operação de servidor e mantém inventário e análises na estação. Uma aplicação web local com FastAPI e navegador teria uma fronteira HTTP adicional, instalação de dois componentes e mais trabalho para manter o estado de interface e o acesso ao sistema de arquivos. SQLite atende ao uso local previsto. Catálogo colaborativo e autenticação central exigiriam desenho separado e dependem de uma necessidade de uso simultâneo confirmada. Tkinter seria suficiente para utilitários menores. PySide6 foi escolhido para a comparação de árvores, modelos paginados e acompanhamento de tarefas. A primeira versão usa regras determinísticas e não envia dados a serviços externos.

## 2. Organização

```text
reorganizator-pro/
  src/reorganizator/
    domain/          Tipos, estados, decisões e regras sem dependência de Qt
    inventory/       Importação de mapa, varredura, fila persistente e cache
    classification/  Identidade, taxonomia, aliases, regras e normalização
    planning/        Duplicidades, conflitos, simulação, revisão e execução
    persistence/     SQLite, migrações e consultas
    windows/         Raízes, atributos, caminhos e políticas de acesso
    reports/         CSV, JSON, XLSX e redação de dados
    ui/              Dashboard, árvores, revisão, operações e configurações
  config/            classification.yaml, aliases.yaml, naming_rules.yaml, exclusions.yaml
  tests/             Dados gerados e testes unitários e de integração
  scripts/           Homologação, diagnóstico e empacotamento
```

Serviços de inventário, classificação e planejamento usam interfaces independentes de Qt. O modelo da interface lê dados paginados. Operações que consultam disco ou banco em volume rodam em trabalhador de segundo plano, com sinais de progresso e atualização visual agregada. As conexões SQLite pertencem a suas threads. A camada de gravação serializa mudanças. Uma instância de trabalho por base impede varreduras simultâneas sobre o mesmo inventário. A execução do plano roda no mesmo trabalhador de segundo plano, com uma trava exclusiva por raiz de execução: enquanto um lote executa, nenhuma varredura, outra execução ou reversão opera sobre as mesmas raízes. A execução entra na `0.2.0`. Na `0.1.0` o pacote exclui os módulos de escrita.

Nesta estação, o Python 3.14.4 reportou SQLite 3.50.4. A implementação deve usar o journal padrão nesse ambiente ou validar um runtime com a correção disponível em 3.51.3 ou posterior ou em backport oficial antes de ativar WAL. O pacote Windows deve repetir essa verificação. [SQLite — correção do WAL](https://www.sqlite.org/wal.html#the_wal_reset_bug)

## 3. Origens e inventário

**Origens suportadas.** O operador escolhe qualquer pasta do computador. O perfil do volume, detectado pelo próprio aplicativo e confirmado na tela, define o que é permitido:

| Perfil | Exemplos | Leitura | Execução |
|---|---|---|---|
| NTFS local | `C:\Users\<usuário>\Documents`, `D:\Arquivo` | Sim, com impressão digital | Sim |
| Espelho do Google Drive | Pasta do Meu Drive em modo espelhamento, como `C:\GoogleDrive\<conta>` | Sim, com impressão digital. Arquivos ficam no disco local | Sim, com as regras da [seção 8](#8-segurança-e-execução) |
| Streaming do Google Drive | Unidade virtual do cliente, como `G:` ou `H:`, inclusive drives compartilhados | Sim, sem impressão digital e sem baixar itens só on-line | Não |
| Rede, removível ou sem identidade de arquivo | UNC, FAT32 e exFAT fora do Drive | Sim, quando acessível | Não |

O perfil fica registrado na raiz e em cada varredura. O aplicativo detecta o espelho do Drive pela configuração local do cliente e pela presença das pastas temporárias dele, como `.tmp.drivedownload` e `.tmp.driveupload`, que ficam fora da varredura e das operações. Na dúvida, a raiz é tratada como NTFS local e o operador informa se ela é sincronizada. Cada raiz espelhada guarda a conta do Drive a que pertence.

**Mapa textual.** Importar o formato ASCII de árvore do Windows, com Windows-1252 para o arquivo diagnosticado e detecção explícita de UTF-8/BOM para outros mapas. Validar cabeçalho, profundidade, pai e entradas não reconhecidas. Preservar a raiz declarada como proveniência textual e solicitar mapeamento explícito para uma raiz Windows quando aplicável. O importador abre somente o TXT. Aplicar exclusões enquanto lê, antes de persistir os ramos. Para itens e descendentes excluídos, guardar apenas contagens e motivo genérico. Diretórios admitidos e vistos apenas no mapa recebem o estado `somente_mapa`. Volume, datas, hash, estado de disponibilidade e confirmação de diretório vazio ficam indefinidos.

**Varredura.** O usuário escolhe e confirma uma raiz autorizada. Enumerar por lotes e guardar fila de diretórios, raiz, instante de observação e versão das exclusões. Usar lotes iniciais de até 1.000 registros e atualizar a interface até quatro vezes por segundo. O ponto de retomada ocorre ao concluir uma unidade de trabalho ou na última transação confirmada. Uma pasta que ficou em progresso retorna à fila. A inserção idempotente evita duplicatas na retomada.

**Incremental.** Quando não houver prova confiável de que um ramo está idêntico, enumerar seus filhos novamente. Reutilizar classificação e hash somente enquanto observação, política e impressão digital aplicáveis coincidirem. Uma pasta com erro de enumeração ou um volume desconectado coloca seu ramo em estado desconhecido. Marcar ausências apenas após concluir com sucesso a enumeração do pai correspondente na mesma rodada. Só afirmar que uma pasta está vazia se a enumeração completa do diretório confirmar zero filhos e nenhum acesso for incerto.

**Metadados.** Guardar caminho relativo e raiz, nome, tipo, extensão, tamanho opcional, criação quando disponível, modificação com precisão disponível, profundidade, atributos do Windows, estado de disponibilidade e código de erro sanitizado. Usar datas UTC no banco e fuso local na interface. Não usar datas do sistema de arquivos como competência fiscal.

**Itens especiais.** Diferenciar arquivo, diretório, referência nativa do Google Workspace, atalho, link simbólico, junção, ponto de nova análise, restrito, indisponível e desconhecido. O adaptador manifesta o estado dos indicadores de metadados e trata informações incompletas como desconhecidas. O comportamento de atributos no Google Drive virtual precisa ser homologado. Links, junções e pontos de nova análise de diretório ficam sem travessia por padrão. A montagem da raiz é confirmada explicitamente. Qualquer exceção futura para um tipo de ponto de nova análise requer validação do provedor e da contenção da raiz. Representações como `.gdoc`, `.gsheet`, `.gslides`, `.gshortcut`, `.lnk` e `.url` usam o tratamento especial. [Google Drive — streaming e espelhamento](https://support.google.com/drive/answer/13401938) · [Microsoft — atributos de arquivo](https://learn.microsoft.com/en-us/windows/win32/fileio/file-attribute-constants) · [Microsoft — pontos de nova análise](https://learn.microsoft.com/en-us/windows/win32/fileio/reparse-points)

## 4. Persistência

| Tabela prevista | Dados e invariantes |
|---|---|
| `roots` | ID, caminho autorizado, tipo de origem, perfil do volume, conta do Drive quando espelhada, identidade do volume quando verificável, autorização de execução, políticas e estado. |
| `scan_runs`, `scan_queue` | Sessão, início/fim, escopo, versão das exclusões, progresso, fila e diagnósticos agregados. |
| `items` | ID, raiz, pai, nome original, chave Windows conservadora, tipo, metadados, disponibilidade, primeira e última observação, status de verificação. |
| `file_hashes` | ID do item, algoritmo, hash, instante e impressão digital associada. Invalidar ao detectar mudança ou dúvida sobre identidade. |
| `clients`, `client_bindings` | Entidade interna estável, código em texto, tipo, status, rótulo oficial, vínculo explícito com raízes/prefixos históricos e proveniência da conferência. Matrículas são vinculadas ao empregador. |
| `rule_revisions`, `categories` | Versão imutável do conjunto de regras aplicado, identificadores estáveis, taxonomia, alias, confiança e checksum. |
| `suggestions` | Item, revisão, categoria, cliente opcional, departamento, exercício, competência, marcadores, evidências, confiança, motivo, destino e estado. |
| `plans`, `operations`, `conflicts` | Plano, escopo, impressão digital das sugestões, operações com tipo (`criar_pasta`, `mover_arquivo`, `mover_pasta`, `transferir_arquivo`, `excluir_arquivo`, `excluir_pasta_vazia`), origem, destino, motivo da exclusão, bytes apurados, bloqueios e dependências. |
| `reviews` | Registro de aprovação, rejeição ou ajuste, operador, instante, revisão aceita, destino aceito e escopo. Exclusões têm aprovação própria. Alterações geram um registro adicional. |
| `executions` | Lote, plano, revisão do plano, operações selecionadas, código de confirmação da prévia, operador, início, pausa, fim e estado. |
| `journal` | UUID, lote, operação, aprovação, estágio, origem, destino, tempos, resultados, impressão digital antes e depois, hashes quando lidos, entrada da Lixeira quando houver, estado da sincronização e códigos de erro. Generaliza o `migration_journal` do laboratório. |
| `transfer_checks` | Conferência de transferência: raízes ou plano comparados, critério, contagens por resultado e itens com divergência. |

Usar chave estrangeira e índices por raiz/pai/nome, tipo/status, cliente, departamento, exercício/competência, confiança, fingerprint, tamanho/hash e destino. Paginar com cursor estável composto por ordenação e ID. Paginação continua válida dentro da mesma revisão de inventário. Para volumes de centenas de milhares de itens, medir consultas indexadas antes de acrescentar busca textual especializada.

Gravar a base e seus arquivos auxiliares fora do Drive e do repositório, em área local sob a conta autorizada. Usar permissões do Windows para base, journal, logs e exportações. Falha na verificação das permissões impede criar ou abrir o catálogo em local inseguro. A proteção em repouso deve considerar a configuração do Windows e do volume. SQLite padrão armazena os dados sem criptografia própria. Backups do catálogo devem usar a API de backup com destino protegido e ser testados por restauração. [SQLite — backup](https://www.sqlite.org/backup.html)

## 5. Classificação, nomenclatura e duplicidades

1. Aplicar exclusões. Identificar raiz, contexto da entidade e tipo. Código explícito preserva zeros. Somente uma ligação inequívoca no cadastro pode atribuir uma entidade. Um prefixo em um departamento ou numa pasta de funcionário usa o contexto local. Divergência entre vínculos, nomes ou papéis deixa pendência. O primeiro incremento usa cadastro local de teste preenchido com dados fictícios. A fonte oficial do piloto, como cadastro mantido pelo administrador ou arquivo exportado de sistema existente, será definida antes de importar dados de clientes.
2. Normalizar apenas a busca por acentuação, pontuação, separador, caixa e aliases versionados. Considerar nome do arquivo, pasta imediata, ancestrais, extensão e metadados disponíveis. Regras que competem apresentam justificativas. A similaridade ortográfica pode sugerir termo documental para revisão. Identidades, códigos e competências exigem evidência própria.
3. Extrair mês dentro de 01 a 12 e validar datas de calendário. Priorizar pistas explícitas e revisar discrepâncias entre o nome do arquivo e o caminho. Um ano isolado pode significar um documento anual. A forma `13-AAAA` requer evidência explícita de décimo terceiro e nunca gera um mês 13. A parcela é um campo separado. Conteúdo de documentos e OCR dependem de autorização e de uma etapa posterior com processamento local.
4. Gerar destino com regra e justificativa. Os padrões permitidos são `AAAA-MM - DOCUMENTO.ext`, `AAAA-MM-DD - DOCUMENTO.ext` e `AAAA - DOCUMENTO.ext`. Preservar extensão e marcadores originais, como `PAGO`, `SEM MOVIMENTO`, `RECALCULADO` e `RETIFICADO`. Um descritor incerto permanece no nome original até revisão. A correspondência textual de lookup não altera a identidade física do item.
5. Pontuar evidências com regras e pesos versionados. Limites iniciais de 95–100 para alta, 80–94 para conferência e abaixo de 80 para manual. A interface exibe pontuação de regra e justificativas. Nenhum limite habilita movimentação. Alteração da regra, da origem ou do destino invalida a aprovação anterior.

Separar **duplicidade exata** de semelhança de nomes, nomes iguais com conteúdo divergente, famílias de versões e possíveis pastas duplicadas. Para confirmar conteúdo idêntico, agrupar por tamanho conhecido e exigir o mesmo SHA-256 confirmado para ambas as observações. Hash só em solicitação explícita, em arquivos regulares com disponibilidade local verificada, com orçamento limitado. Se a leitura falhar ou metadados indicarem alteração antes ou depois, descartar o resultado. Arquivos de localidade desconhecida, nativos, atalhos, excluídos ou apenas na nuvem ficam fora do hash. Buscar nomes similares em grupos limitados por contexto para evitar comparação de todos com todos. Identificar resíduos por padrões configuráveis e manter resultados segmentados por cliente. A triagem nunca consolida, exclui ou substitui item. Ela pode sugerir a exclusão de uma cópia exata ou de um resíduo, e a sugestão vira operação do plano somente depois de aprovada pelo operador, conforme a [seção 8](#8-segurança-e-execução).

## 6. Simulação e revisão

Para cada ação prevista, mostrar identificador, origem, destino exato proposto, tipo, motivo, evidências, revisão da regra, confiança, tamanho conhecido, riscos, bloqueios e dependências. A prévia agrega contagem, volume conhecido e itens com tamanho indefinido. A política inicial trata movimentos encadeados, ciclos e mudanças apenas de caixa como conflitos para revisão. Nenhum diretório de destino é criado na simulação.

O plano executável tem seis tipos de operação:

| Tipo | Origem da operação | Observação |
|---|---|---|
| `criar_pasta` | Gerada pela simulação para cada pasta de destino que ainda não existe | Dependência das operações que levam itens para ela. Mostrada na prévia. |
| `mover_arquivo` | Proposta aceita ou destino ajustado pelo operador | Inclui renomear. Mesmo volume. |
| `mover_pasta` | Operador escolhe mover uma pasta inteira | A pasta vai com todo o conteúdo. A prévia mostra quantos itens e bytes seguem com ela. |
| `transferir_arquivo` | Origem e destino em volumes diferentes | Copia, confere e só então envia a origem à Lixeira. |
| `excluir_arquivo` | Cópia exata confirmada por SHA-256, resíduo configurado ou marcação manual do operador | Sempre para a Lixeira. Aprovação própria. |
| `excluir_pasta_vazia` | Gerada pela simulação para pastas de origem que ficarão vazias depois das demais operações, ou marcada pelo operador | Só executa se a pasta estiver vazia no momento da execução. |

A simulação calcula quais pastas de origem ficarão vazias quando todo o conteúdo conhecido sair delas. Uma pasta com item excluído pela política, acesso incerto ou leitura parcial não entra nessa lista. A árvore proposta mostra as pastas novas, as que saem e as que serão excluídas.

Detectar destino existente, destinos planejados sobrepostos, ancestral que é arquivo, origem e destino equivalentes, colisão em semântica Windows, travessia fora da raiz, caminhos de dispositivo e UNC não autorizados, fluxos alternativos do NTFS, nomes reservados, componentes inválidos, segmentos longos, pontos de nova análise no caminho, origem alterada, acesso desconhecido e origem/destino em política de exclusão. Detectar também movimentos que atravessam a fronteira de uma raiz sincronizada: entrar no espelho do Drive envia o item à nuvem, sair dele o remove da nuvem, e passar de uma conta do Drive para outra cria um arquivo novo na conta de destino. Esses casos aparecem como risco na prévia. Comparações normalizadas são um alerta complementar. A verificação do caminho real prevalece e é repetida na execução. Medir caminho completo em UTF-16 e o tamanho de cada segmento, com orçamento dependente do provedor e política inicial conservadora. [Microsoft — limites de caminhos](https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation)

Ações de revisão incluem aceitar, rejeitar, ajustar destino dentro de raízes permitidas, acrescentar categoria e propor revisão de regra. Ações de exclusão incluem marcar um arquivo ou pasta para excluir, com motivo obrigatório, e aceitar ou rejeitar as sugestões de exclusão. Antes de aprovar seleção em lote, mostrar contagem, valores agregados e operações impedidas, com as exclusões separadas das movimentações. A aprovação é da revisão atual do plano. Aprovar não altera arquivos. Só a execução, descrita na [seção 8](#8-segurança-e-execução), altera. Alteração da origem, do destino, das regras, da aprovação ou perda de evidência relevante torna a operação pendente de revalidação.

## 7. Interface e relatórios

- **Dashboard.** Totais de arquivos, pastas, bytes conhecidos, profundidade, classificados, pendentes, duplicidades confirmadas/possíveis, conflitos e aprovados. Exibir modo mapa e campos indisponíveis quando aplicável.
- **Explorador e comparador.** Árvore atual e proposta lado a lado, expansão sob demanda, busca por arquivos ou pastas e filtros por cliente, departamento, exercício e competência.
- **Central de classificação.** Justificativas, confiança, origem, destino, filtros, rejeição, aprovação individual e em lote, edição de destinos e categorias.
- **Central de operações.** Fila do plano com estados e histórico. Executar lote com prévia e código de confirmação, pausar, retomar, recuperar após interrupção e reverter execuções individualmente ou em lote. Mostrar progresso, executadas, falhas, bloqueadas, revertidas e pendentes de sincronização.
- **Conferência de transferência.** Comparar origem e destino depois de uma execução ou entre duas pastas quaisquer, com o resultado descrito na [seção 8.8](#88-conferência-de-transferência) e exportação da lista de divergências.
- **Configurações.** Raízes, regras, nomenclatura, categorias, exclusões, confiança e limites. Validar o YAML e mostrar alterações antes de ativar novas regras.
- **Relatórios.** Paginar resultados e escrever CSV, JSON e XLSX sem carregar toda a seleção. Marcar campos desconhecidos e a natureza da fonte. Neutralizar fórmulas em campos de texto no CSV/XLSX, inclusive nomes iniciados por `=`, `+`, `-` ou `@`. Usar destino local escolhido e protegido. Suprimir credenciais, conteúdo e nomes de itens protegidos das exportações e logs operacionais.
- **Visual.** A barra de título apresenta `Reorganizator Pro | Versão` e a versão do pacote. O menu lateral separa análise e organização. Em Configurações → Tema, Claro e Escuro aplicam cores de fundo, superfícies e texto com destaque azul. A preferência é local por usuário do Windows. Manter base de 16 px, foco visível, atalhos de teclado e contraste para estados, inclusive em escalas altas do Windows.

## 8. Segurança e execução

### 8.1 Política de exclusões

Exclusões padrão abrangem chaves, certificados `.pfx`, `.p12`, `.pem` e `.key`, cofres de senhas, tokens, credenciais, backups e diretórios sensíveis configurados. Evitar enumerar descendentes de área excluída. Registrar contagens e razão genérica quando possível. Nunca persistir segredos, conteúdo ou nome de item excluído em diagnóstico comum. O administrador valida as exclusões antes do piloto e é responsável por autorizar revisões específicas da política. Caminhos e destinos autorizados são conferidos por componente, sem aceitar saltos por reparse point. O aplicativo não requer credenciais do Google Drive, APIs externas, acesso remoto ou permissões de administrador, inclusive para executar. Itens excluídos pela política nunca são movidos, copiados ou enviados à Lixeira individualmente. Uma pasta que contenha ramo excluído não pode ser alvo de `mover_pasta` nem de exclusão.

### 8.2 Raízes de execução

O operador autoriza a execução por raiz, separadamente da leitura. Só raízes com perfil NTFS local ou espelho do Google Drive aceitam essa autorização. O aplicativo recusa executar em streaming do Drive, rede, removível ou volume sem identidade de arquivo, e informa o motivo. Origem e destino de toda operação precisam estar dentro de raízes de execução autorizadas, conferidas componente a componente e sem atravessar ponto de nova análise. Uma raiz pode ser ao mesmo tempo origem e destino, que é o caso de reorganizar uma pasta por dentro.

Antes da primeira execução em uma raiz, o aplicativo pede que o operador confirme como recuperará os arquivos se algo der errado, por exemplo backup independente ou lixeira do Drive. Ele também grava, em pasta local protegida fora da raiz, um manifesto do lote com origem, destino, tamanho e impressão digital de cada item. O manifesto permite reconstruir o estado anterior à mão, mesmo sem o catálogo.

### 8.3 Ordem e lotes

A execução trabalha por lote de operações aprovadas da revisão atual do plano. O lote padrão tem até 500 operações, configurável até 5.000. Antes de cada lote, o aplicativo revalida tudo, mostra a prévia com contagens por tipo, bytes, exclusões, riscos de sincronização e operações bloqueadas, e exige o código de confirmação dessa prévia. Operações bloqueadas não impedem as liberadas do mesmo lote, mas aparecem no resultado.

Dentro do lote, a ordem é fixa: `criar_pasta` dos níveis mais rasos para os mais profundos, `mover_pasta`, `mover_arquivo` e `transferir_arquivo` respeitando as dependências, `excluir_arquivo` e, por último, `excluir_pasta_vazia` das pastas mais profundas para as mais rasas. Uma operação cuja dependência falhou fica bloqueada. A pausa vale entre operações e responde em até 1 s depois da chamada atual do sistema de arquivos. O cancelamento termina a operação em curso e deixa o resto pendente.

### 8.4 Revalidação e escrita

Antes de cada operação o executor revalida, no disco, a identidade e a impressão digital da origem aprovada, o caminho real, a ausência do destino, a política de acesso e a autorização da raiz. Qualquer diferença deixa a operação pendente de nova aprovação, sem escrever.

- **`criar_pasta`.** Cria somente o último componente, num pai cuja identidade foi conferida. Se a pasta já existir e não estiver no plano como criada por ele, a operação passa a "já existia" e não será removida na reversão.
- **`mover_arquivo`.** Renomeação pelo handle aberto, sem substituição, como no laboratório. Destino que aparecer durante a operação preserva os dois itens. Arquivo aberto ou bloqueado por outro programa fica bloqueado com o erro retornado. Mesmo volume apenas. Não há cópia seguida de exclusão como alternativa automática.
- **`mover_pasta`.** Renomeação da pasta pelo handle, sem substituição. Antes, o executor enumera a subárvore e compara contagem, nomes e impressões digitais com a última varredura. Qualquer diferença, ponto de nova análise, ramo excluído ou acesso incerto bloqueia a operação.
- **`transferir_arquivo`.** Usada só entre volumes diferentes e nunca escolhida automaticamente como alternativa a um movimento que falhou. Copia para o destino sem sobrescrita, calcula o SHA-256 dos dois lados, confere tamanho e data de modificação e só então envia a origem à Lixeira. Se a conferência falhar, a cópia vai para a Lixeira e a origem fica intacta.
- **`excluir_arquivo` e `excluir_pasta_vazia`.** Seguem a seção 8.5.

### 8.5 Exclusão para a Lixeira

O aplicativo nunca apaga em definitivo. Toda exclusão envia o item à Lixeira do Windows, e o journal guarda o nome da entrada na Lixeira para permitir a restauração. Se o Windows não puder reciclar o item, por exemplo por falta de espaço na Lixeira ou por volume sem Lixeira, a operação é recusada e o item fica onde estava. Uma exclusão só é dada como concluída quando a origem sumiu e a entrada correspondente existe na Lixeira.

Cada exclusão tem um motivo registrado:

| Motivo | Condição para executar |
|---|---|
| Cópia exata | SHA-256 dos dois arquivos calculado na mesma rodada e igual, a cópia mantida conferida no disco no momento da execução e fora de qualquer outra exclusão do lote. |
| Resíduo | Padrão configurado e versionado, como arquivo temporário do Office (`~$*`). Nunca por semelhança de nome. |
| Origem já transferida | Arquivo marcado como "presente igual" por conferência de transferência com SHA-256 (seção 8.8), feita sobre o estado atual do destino. |
| Pasta vazia | Enumeração completa no momento da execução confirma zero filhos e nenhum acesso incerto. |
| Decisão do operador | Marcação manual com motivo, item por item ou por seleção, com confirmação própria. |

Regras e classificação nunca aprovam exclusão sozinhas. Exclusão é aprovada separadamente das movimentações, e a prévia mostra a lista e o volume do que vai para a Lixeira.

### 8.6 Google Drive espelhado

No espelhamento, o Meu Drive fica inteiro no disco local em NTFS, e o cliente do Drive reproduz na nuvem o que acontece na pasta. O aplicativo trata essa pasta como NTFS local, com estes cuidados:

- Movimentos e renomeações dentro da mesma conta são reproduzidos na nuvem como movimento. A homologação confirma se o item mantém o mesmo identificador, compartilhamentos e histórico de versões.
- Exclusão local manda o item para a Lixeira do Windows e para a lixeira do Drive. A restauração preferencial é pela lixeira do Drive, que mantém o item original. Restaurar pela Lixeira do Windows pode criar um arquivo novo na nuvem. A homologação registra qual comportamento o cliente instalado apresenta.
- Mover para fora do espelho remove o item da nuvem. Passar de uma conta para outra cria um item novo na conta de destino e remove o da conta de origem. Esses casos exigem confirmação específica na prévia e, na primeira entrega, ficam bloqueados entre contas diferentes.
- Arquivos `.gdoc`, `.gsheet`, `.gslides` e atalhos representam itens nativos da nuvem. Ficam bloqueados para mover e excluir até a homologação comprovar o comportamento no espelho.
- Drives compartilhados continuam em streaming no cliente e ficam fora da execução.
- Antes do lote, o operador confirma que o cliente não tem envios pendentes. Depois, o journal marca a sincronização como `pendente` até o operador registrar `confirmada` ou `divergente`, como no laboratório. A confirmação no disco e a da nuvem continuam sendo evidências separadas.

### 8.7 Journal, recuperação e reversão

O journal registra intenção durável antes de cada ação e confirmação depois de revalidar a integridade. Depois de uma interrupção, a recuperação confere os dois caminhos de cada operação em aberto. Origem existente com destino ausente e identidade confirmada volta à fila, com nova aprovação quando necessária. Origem ausente com destino existente e identidade comprovada recebe confirmação recuperada. Numa transferência, cópia parcial ou com SHA-256 diferente vai para a Lixeira e a origem é mantida. Os demais casos exigem intervenção manual. A recuperação não move arquivos.

A reversão, individual ou em lote, usa as mesmas verificações, preserva destino ocupado e registra a ação inversa. Ela devolve arquivos e pastas movidos, restaura da Lixeira o que foi excluído pela execução, se a entrada ainda existir e o caminho original estiver livre, e remove apenas pastas criadas pela execução que estejam vazias. Itens já esvaziados da Lixeira não podem ser revertidos pelo aplicativo, e a tela informa isso.

### 8.8 Conferência de transferência

A conferência responde se tudo o que estava na origem chegou ao destino. Ela é somente leitura e funciona de duas formas:

- **Por plano.** Depois de um lote, nova varredura das raízes envolvidas confirma, para cada operação executada, o item no destino com a mesma identidade ou o mesmo SHA-256 e a ausência na origem. Itens que continuam nas pastas de origem sem operação no plano aparecem como "ficou para trás".
- **Entre duas pastas.** O operador escolhe origem e destino, por exemplo uma cópia feita à mão. O aplicativo emparelha pelo caminho relativo e, para o que não emparelhar, por tamanho e SHA-256 em qualquer lugar do destino, o que encontra itens renomeados ou reorganizados. O hash é calculado sob demanda, com orçamento e só em arquivos com conteúdo local.

O resultado classifica cada item como presente igual, presente com conteúdo diferente, ausente no destino ou só no destino, com contagens, volume e exportação em CSV, JSON ou XLSX. Itens presentes iguais por SHA-256 podem virar `excluir_arquivo` com motivo "origem já transferida", sujeitos à aprovação da seção 8.5.

## 9. Homologação e critérios verificáveis

Todos os testes serão executados com árvore gerada para homologação. Os critérios EXE rodam primeiro em árvores fictícias em NTFS local e depois numa pasta fictícia autorizada dentro do espelho do Google Drive. A `0.2.0` só é liberada para pastas reais depois de todos aprovados. As metas abaixo são propostas iniciais e devem ser medidas no Windows x64 de referência, registrando versão, armazenamento, RAM e tamanho do conjunto. Cada fase publica seu resultado no handoff.

| ID | Critério | Verificação |
|---|---|---|
| INV-01 | Mapa importa hierarquia sem abrir a raiz referenciada e informa erros de recuo ou codificação. | Mapas fictícios com CP1252, UTF-8 e linhas inválidas. Monitorar acessos ao disco. |
| INV-02 | Fluxos de inventário, simulação e conferência de transferência preservam nomes, caminhos, conteúdo, tamanho, data de modificação e atributos dos arquivos de origem. | Fotografias da árvore antes e depois. Interceptar primitivas de escrita na origem. |
| INV-03 | Retomada após interrupção não duplica registros e acesso negado não produz exclusão indevida ou falso vazio. | Cancelamento, falhas de acesso, desconexão fictícia e retomada. |
| SEG-01 | Caminhos restritos, links, junções, reparse points, placeholders ambíguos e arquivos nativos não escapam à política. Nenhum nome excluído chega ao banco pelo importador. | Estruturas fictícias Windows, importação de mapa com ramos protegidos e adaptador simulado que detecta tentativas de abrir conteúdo ou acessar fora da raiz. |
| CLS-01 | Código com zeros persiste e múltiplas entidades possíveis seguem para revisão. Aliases documentais não alteram vínculo. | Casos fictícios com prefixos repetidos, códigos parecidos e matrículas. |
| CLS-02 | A regra extrai datas válidas, mantém marcadores e isola `13-AAAA` sem contexto. | Tabela de casos com retificação, recálculo, meses, parcelas e discrepâncias. |
| DUP-01 | Exata somente com hash de ambos. Nenhuma leitura de conteúdo na varredura padrão. | Arquivos homônimos diferentes, iguais entre clientes e placeholders fictícios. |
| SIM-01 | Plano lista origem, destino, volume, conflitos e dependências. Bloqueia colisões inclusive em lotes e invalida aprovação desatualizada. | Origem modificada, destino existente, diferenças de caixa, dispositivo reservado, caracteres e caminho longo. |
| UI-01 | Árvores e tabelas paginadas continuam consultáveis durante a varredura. | Massa fictícia de 300 mil itens. Metas iniciais de página indexada em até 500 ms no p95 e resposta à solicitação de pausa em até 1 s após retorno da chamada atual do provedor. |
| EXP-01 | CSV, JSON e XLSX preservam os campos conhecidos, protegem nomes restritos e neutralizam fórmulas. | Conferência de saída com conteúdo de teste e entradas potencialmente perigosas. |
| MIG-01 | Corridas, interrupção e conflito de reversão preservam a integridade sem sobrescrita. Aprovado no laboratório NTFS e no Drive de teste em `0.1.0.dev12`. | Injeção de falha antes/depois da operação, destino criado concorrentemente e recuperação em volumes fictícios autorizados. |
| EXE-01 | Plano executável cria pastas, move e renomeia arquivos e pastas inteiras em NTFS local, na ordem da seção 8.3, e a árvore final é igual à árvore proposta. | Árvore fictícia com 14 níveis, pastas novas em vários níveis, renomeações, pasta inteira movida, dependência que falha e lote de 5.000 operações. Medir tempo por operação. |
| EXE-02 | Revalidação bloqueia origem alterada, destino ocupado, subárvore modificada, arquivo aberto, ramo excluído, ponto de nova análise e raiz sem autorização de execução, sem escrever. | Alterações injetadas entre a aprovação e a execução e arquivo mantido aberto por outro processo. |
| EXE-03 | Exclusão só vai para a Lixeira, nunca em definitivo. Item que não cabe na Lixeira é recusado e permanece. Pasta deixa de ser excluída se receber um filho. Reversão restaura da Lixeira. | Cópias exatas, resíduos, marcação manual, pasta que ficou vazia, arquivo maior que a capacidade configurada da Lixeira e restauração. |
| EXE-04 | Interrupção em qualquer ponto do lote, inclusive no meio de uma transferência, é recuperada sem perda e sem duplicar operação. Reversão em lote devolve a árvore anterior e remove só pastas criadas e vazias. | Encerramento abrupto do processo em cada tipo de operação, pausa, cancelamento e retomada. |
| EXE-05 | No espelho do Drive, movimentos, renomeações, criação de pastas e exclusões chegam à nuvem como esperado. Movimento entre contas fica bloqueado e `.gdoc`, `.gsheet`, `.gslides` e atalhos ficam bloqueados. Recusa execução em streaming. | Pasta fictícia autorizada no espelho, conferência pelo site ou pela API do Drive com autorização do operador, registro de identificador, compartilhamento e versões antes e depois. |
| EXE-06 | Conferência de transferência acusa todo item ausente, diferente ou deixado para trás e não reporta falso "presente igual". | Cópia manual incompleta, arquivo renomeado no destino, mesmo nome com conteúdo diferente e item fora do plano na origem. |
| EXE-07 | Transferência entre volumes só envia a origem à Lixeira depois do SHA-256 igual nos dois lados. | Segundo volume NTFS fictício (VHDX), falha injetada na cópia e destino corrompido antes da conferência. |
| DIST-01 | Distribuição só é marcada pronta após execução do pacote em máquina limpa. | Smoke do instalador, abertura, scan fictício, revisão, exportação e verificação de licenças. |
