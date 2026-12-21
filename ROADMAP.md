# Reorganizator Pro — etapas e homologação

**Handoff inicial · 1 de dezembro de 2026**

| Fase | Entrega | Critério para concluir | Estado |
|---|---|---|---|
| 0 Diagnóstico | Leitura integral do mapa, métricas, padrões, riscos e taxonomia preliminar. | Integridade estrutural, contagens reconciliadas e decisões ligadas às evidências. | Concluída com mapa textual. |
| 1 Especificação | PRD, SPEC, plano documental, roadmap e instruções do projeto. | Documentos coerentes, critérios de aceite vinculados e decisões de arquitetura registradas. | Documentação inicial para homologação. Versão documental 0.2 em 3 de dezembro de 2026, com a execução em pastas reais. |
| 2 Inventário | Importador TXT, adaptador Windows, SQLite, fila retomável e relatório local inicial. | INV-01 a INV-03 e SEG-01 em estrutura fictícia. | Base em `0.1.0.dev4`, comparação de rodadas em `0.1.0.dev11`. Desconexão e casos específicos do provedor pendentes. |
| 3 Classificação | Cadastro e vínculos, taxonomia YAML, aliases, competências, nomenclatura e triagem de duplicidades. | CLS-01, CLS-02 e DUP-01 com casos fictícios representativos. | Implementada e validada localmente em `0.1.0.dev5`. |
| 4 Simulação | Plano persistente, riscos, dependências, aprovação e exportação. | SIM-01 e EXP-01. Simulação sem alterações na origem e no destino. | Implementada e validada localmente em `0.1.0.dev6`. |
| 5 Interface | Dashboard, árvores, comparador, revisão, operações e configurações com PySide6. | UI-01 e fluxo completo até exportação. | Comparação de varreduras no Painel aceita pelo operador em `0.1.0.dev11`. Verificação com Narrador em `0.1.0.dev13`, com duas correções de foco e nome. O operador dispensou o aceite ouvindo o Narrador. |
| 6 Migração | Aprovações, execução controlada, journal, recuperação e reversão. | MIG-01 em massa fictícia e componentes de escrita homologados. | Laboratório NTFS local em `0.1.0.dev9`. Homologação do provedor e liberação para dados reais pendentes. |
| 7 Testes e homologação | Regressão, segurança, desempenho, usabilidade e comportamento do provedor em ambiente autorizado. | Evidência de cada critério aplicável e registro de limitações. | Validação técnica local em `0.1.0.dev10`. Aceite da comparação em `0.1.0.dev11`. Movimentação no Drive de teste aceita em `0.1.0.dev12`. Itens só na nuvem, referências nativas, atalho do Drive e queda da conexão verificados em `0.1.0.dev13`. O atalho do Drive é indistinguível de um arquivo pelo Windows. Encerramento do cliente no meio da varredura e comparação entre sessões do cliente em `0.1.0.dev14`. Movimentação de itens só na nuvem, nativos e atalhos fica para a liberação da migração, fora da `0.1.0`. |
| 8 Distribuição | Executável Windows x64, instalação e manual. | DIST-01 em máquina limpa e checagem de componentes e licenças. | Instalador `0.1.0rc1` com conferência de componentes e licenças e smoke aprovado na estação de desenvolvimento. Máquina limpa pendente. |
| 9 Execução em pastas reais | Raízes de execução, plano executável com criação de pastas, movimento de arquivos e pastas, transferência entre volumes, exclusão para a Lixeira, reversão, recuperação e conferência de transferência, na CLI e na interface. | EXE-01 a EXE-07 em árvores fictícias e na pasta de teste do espelho do Drive. DIST-01 repetido com a `0.2.0`. | Especificada na versão documental 0.2. Incrementos 1 a 7 implementados em `0.2.0.dev7`, na CLI e na interface. Falta a homologação no espelho. |

A primeira entrega operacional reúne as fases 2 a 5, passa pelos testes aplicáveis da fase 7 e pode ser empacotada separadamente em modo somente leitura. O marco proposto é `0.1.0`. A numeração será aplicada ao código e ao artefato quando houver aplicação. O fluxo de migração não integra esse marco. A execução em pastas reais é o marco `0.2.0` (etapa 9).

Para o primeiro incremento, criar uma árvore fictícia com hierarquia de 14 níveis, aliases, nomes ambíguos, itens em diferentes estados e colisões. Implementar o importador e a persistência antes da enumeração do volume. Depois, conectar o scanner somente leitura e medir retomada. A documentação está na [SPEC.md](SPEC.md).

Até esta entrega foram verificados o mapa e a base documental. Ainda faltam testes de software, medições de desempenho, verificação de atributos no volume virtual e homologação dos fluxos de execução. Antes do piloto real, confirmar com o administrador a fonte oficial do cadastro de clientes, os vínculos ambíguos, a área oficial para documentos transversais, a política de exclusões e os nomes finais de categorias. Os casos duvidosos seguem para revisão. O primeiro incremento pode usar cadastro fictício e exclusões padrão.

Para a publicação inicial no GitHub, foram conferidos os links relativos entre os seis documentos Markdown e revisado o conteúdo para manter fora do repositório o mapa real, dados de clientes e credenciais. A especificação segue na versão documental 0.1.

## Retomada local da Etapa 2 · 1 de dezembro de 2026

O handoff anterior registra `0.1.0.dev3` no commit `97f7b0d` do Codex Cloud. O checkout local e o GitHub estavam na base documental `8a89598`. A listagem do Cloud nesta sessão não retornou a tarefa e o patch não estava disponível. O lote `0.1.0.dev4` reimplementa a base a partir da especificação e acrescenta o relatório agregado. Esta edição identifica seu próprio esquema SQLite e requer um catálogo novo para a retomada.

- O importador lê mapas ASCII em UTF-8, UTF-8 com BOM ou Windows-1252. Reconhece também a saída OEM quando o cabeçalho localizado permite identificá-la. Valida hierarquia e aplica exclusões antes de gravar. Erros de estrutura revertem a importação.
- A varredura usa metadados do Windows e confirma cada pasta em uma transação. O retorno após interrupção reaproveita a fila pendente. Acesso negado e troca da raiz ou de uma subpasta enfileirada geram erro agregado e estado `parcial`. Processamentos pendentes usam a mesma versão de política.
- A pasta SQLite usa permissões do Windows e o journal de rollback. A abertura verifica a pasta, a base e arquivos auxiliares existentes. O relatório JSON e CSV usa contagens e rótulos fixos. Cada rodada tem histórico próprio.

Validação local em Windows x64 com Python 3.14.4 e SQLite 3.50.4. O pytest cobriu 23 cenários e o Ruff verificou lint e formatação. Uma instalação em ambiente virtual conferiu o pacote Python, incluiu a migração SQL e executou importação de saída do `TREE /A`, varredura e relatório CSV sobre uma árvore fictícia. Os metadados da origem ficaram iguais antes e depois. O repositório não possui workflow de CI ou deploy configurado para este lote.

O próximo lote da Etapa 2 prevê reconciliar observações entre rodadas, confirmando ausências somente após leitura bem-sucedida da respectiva pasta pai. A homologação no Google Drive virtual, a revisão da política definitiva de exclusões e a distribuição Windows continuam pendentes.

## Etapa 3 · 1 de dezembro de 2026

- **CLS-01.** O cadastro e os vínculos explícitos ficam associados à revisão aplicada. Códigos e matrículas preservam os zeros. A matrícula é contextualizada pelo empregador. Conflitos de identidade, perfil ou situação cadastral entram na fila de revisão. A migração 002 preserva os inventários existentes.
- **CLS-02.** Taxonomia, aliases, nomenclatura e limites de confiança vêm de YAML validado. As propostas são persistidas com evidências e revisão consultável. O motor compara o nome do arquivo com os períodos da hierarquia, valida datas de calendário e exige contexto de décimo terceiro e parcela para esse destino. Mantém os marcadores do nome. Marcadores presentes somente em ancestrais ficam registrados para revisão.
- **DUP-01.** A triagem distingue homônimos divergentes, semelhança de nomes, famílias de versões, pastas possíveis e resíduos. Duplicidade exata exige dois SHA-256 iguais para o mesmo tamanho com identidade revalidada. O hash requer comando explícito e usa orçamento por chamada. As leituras se limitam a arquivos regulares em volume local NTFS. Metadados verificados antes e depois da leitura invalidam evidência desatualizada. Inventários anteriores à migração exigem nova varredura para habilitar hash. [Microsoft — metadados do arquivo](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_basic_info) · [Microsoft — opções de abertura](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)

Validação com 44 testes aprovados em Windows x64 e Python 3.14.4. Ruff aprovou lint e formatação. A revisão de código independente reproduziu seis casos de classificação indevida e agrupamento, todos corrigidos e cobertos pela suíte. O pacote wheel `0.1.0.dev5` foi instalado em ambiente virtual limpo. O smoke confirmou a migração empacotada, o fluxo de CLI e a preservação de caminhos, conteúdo, tamanho, data de modificação e atributos na origem fictícia.

Um mapa fictício de 32.630 diretórios e 14 níveis foi importado em 0,55 s e classificado em 5,03 s nesta estação. A primeira página de 50 itens retornou em 5 ms e a triagem do mapa levou 0,25 s. São medições locais de uma execução com mapa textual. As metas da fase 7 usam outra massa, com arquivos e carga de interface.

O repositório não tem pipeline de CI ou deploy configurado. A reconciliação incremental da etapa 2, a homologação do Google Drive virtual e a distribuição de um instalador Windows permanecem no roadmap. A etapa 4 passa a consumir as propostas persistidas para simulação. Os comandos desta etapa registram dados internos no catálogo local e preservam a origem e os destinos virtuais.

## Etapa 4 · 1 de dezembro de 2026

- **SIM-01.** A migração 003 cria `plans`, `operations`, `conflicts` e `reviews` e preserva os catálogos anteriores. `simular` gera operações hipotéticas a partir das propostas com destino. O plano informa origem, destino exato, bytes conhecidos, arquivos sem tamanho, diretórios virtuais a criar, bloqueios e riscos. Origem e destino são comparados por chaves absolutas em semântica Windows, com conversão para maiúscula por unidade e sem normalização Unicode. Assim o plano detecta destino existente, destinos sobrepostos no mesmo lote, inclusive por caixa, ancestral que é arquivo, movimentos encadeados e ciclos, mudança apenas de caixa e destino dentro da origem. A validação dos componentes cobre travessia, caminho absoluto, de dispositivo ou UNC, fluxo alternativo, caracteres inválidos, nomes reservados, segmento acima de 255 e caminho acima de 259 unidades UTF-16. Ancestrais do destino passam por ponto de nova análise e acesso incerto, e a origem é conferida como alterada ou ausente. A colisão normalizada (NFKC e casefold) é um alerta complementar. Na varredura, a origem é revalidada pela impressão digital da etapa 3 e o destino é consultado por metadados com `FILE_FLAG_OPEN_NO_RECALL`. Planos de mapa usam somente o catálogo e ficam bloqueados por `origem_nao_verificavel`.
- **Revisão.** `aprovar` revalida o plano e mostra a prévia com selecionadas, elegíveis, bytes, impedidas e o código `revisao_plano`. A gravação exige esse código, e operações bloqueadas nunca são aprovadas. Aprovações e rejeições ficam vinculadas à impressão digital da operação, que reúne origem, destino, revisão de regras, raiz, estado observado da origem e conflitos. Ajuste de destino, mudança na origem ou novo conflito no lote passam a operação para `revalidacao_pendente`. `reviews` registra aprovação, rejeição e ajuste por acréscimo, com operador e horário.
- **EXP-01.** `exportar` grava CSV (UTF-8 com BOM), JSON e XLSX (`openpyxl` 3.1.5 em modo `write_only`) em páginas de 1.000 operações. CSV e XLSX neutralizam textos iniciados por `=`, `+`, `-`, `@`, tabulação e quebras de linha. O XLSX remove caracteres de controle inválidos e não contém células de fórmula. Componentes cobertos pela política de exclusões saem como `[protegido]`. Tamanho ausente sai como `desconhecido`, e a fonte e o modo de verificação acompanham cada linha. A saída exige pasta local privada, fora de repositórios Git e das raízes do plano. O arquivo é escrito com nome temporário e renomeado sem substituição.

Validação em Windows x64 com Python 3.14.4: 56 testes aprovados ao executar a suíte completa como usuário não elevado (`runas /trustlevel:0x20000`). Ruff aprovou lint e formatação. Na sessão elevada de Administrador, dois testes de inventário anteriores a esta etapa falham porque a ACE de negação de `FILE_LIST_DIRECTORY` é aplicada, mas não impede a listagem nesse token. É uma limitação do ambiente, e os dois testes passam fora da elevação. Um teste intercepta `CreateFile` com acesso de escrita ou abertura de conteúdo, criação de pasta, renomeação, exclusão e `ReadFile` durante simulação, revalidação, ajuste, aprovação e rejeição. A origem fictícia ficou idêntica. O wheel `0.1.0.dev6` foi instalado em ambiente virtual limpo, com migração 003 e dependências. O smoke pela CLI instalada percorreu varredura, classificação, simulação, prévia, aprovação confirmada e exportação XLSX. Nenhum diretório de destino foi criado, e a origem manteve nomes, tamanhos, atributos e datas.

Medição local de uma execução: 4.800 operações e 5.703 diretórios virtuais em 100 clientes fictícios. `simular` levou 4,2 s, `revalidar` 4,4 s e uma página de 50 operações 39 ms. As exportações CSV, JSON e XLSX levaram 2,2 s, 2,4 s e 3,7 s. O custo da revalidação cresce com a profundidade, porque cada origem confere a cadeia de pastas. Para a massa de 300 mil itens da fase 7, convém reaproveitar a verificação das pastas pai e medir de novo antes da interface.

O repositório não tem pipeline de CI ou deploy configurado. A reconciliação incremental da etapa 2, a homologação no Google Drive virtual, inclusive dos limites de caminho do provedor, e o instalador Windows continuam no roadmap. A etapa 5 passa a consumir `plano`, `aprovar`, `ajustar` e `exportar` na interface PySide6.

## Etapa 5 · 1 de dezembro de 2026

- **Interface.** PySide6-Essentials 6.12.1 com Qt Widgets, em `reorganizator.ui`. A janela tem cinco abas: painel, explorador e comparador, classificação, operações e configurações. Abra com `python -m reorganizator.ui` ou com o executável `reorganizator-interface`. A barra superior escolhe inventário, classificação e plano. A camada Qt chama funções sem dependência de Qt em `browse.py` (consultas paginadas) e `ui/jobs.py` (tarefas). Domínio, banco e sistema de arquivos ficam fora da interface.
- **Painel.** Importa mapa TXT, varre uma origem confirmada, pausa, retoma, classifica, consulta duplicidades, calcula hash com orçamento escolhido e simula planos com estados, tipos e raiz de destino. Mostra os totais da SPEC §7. Bytes, itens sem tamanho e pastas vazias aparecem como indisponíveis no modo mapa.
- **Explorador e comparador.** A árvore atual e a proposta ficam lado a lado, com expansão sob demanda e páginas de 200 itens. A árvore proposta usa os destinos do plano ou, sem plano, os da classificação. Ela percorre o índice de destinos por saltos, com uma busca por filho, sem ler todos os descendentes. Destinos repetidos aparecem como folhas separadas. A busca por nome trata `%` e `_` como texto.
- **Classificação.** Propostas paginadas com filtros por estado, cliente, departamento, exercício, competência, categoria e caminho, além de justificativas, marcadores e confiança. As opções de filtro ficam guardadas por classificação, porque as propostas não mudam depois de criadas.
- **Operações.** Tabela paginada com seleção múltipla, filtro por situação, detalhes e histórico de revisões de cada operação. Inclui revalidação, aprovação da seleção ou do plano inteiro, rejeição, ajuste de destino e exportação CSV, JSON ou XLSX. A aprovação revalida, mostra a prévia com o código `revisao_plano` e grava somente após confirmação. Uma seleção com operação bloqueada é recusada antes da confirmação.
- **Configurações.** Mostram o catálogo e permitem abrir outro. A pasta de regras YAML e o cadastro são validados, e as diferenças em relação às regras padrão (categorias, aliases, limites, marcadores e resíduos) aparecem antes de ativar a revisão para a próxima classificação. A política de exclusões aparece só para leitura. As escolhas valem para a sessão. A interface não grava preferências no registro nem fora do catálogo.
- **Threads.** Cada conexão SQLite pertence à sua thread. São três conexões: leitura das páginas, agregados (painel, opções de filtro e resumo do plano) e trabalho, que serializa uma tarefa por vez. `resume_scan` aceita `should_stop`, consultado antes de cada pasta e a cada entrada. A pausa reverte a pasta em leitura, que volta para a fila, com a mesma semântica já testada para `Ctrl+C`. Fechar a janela durante a varredura pausa a tarefa. O progresso é limitado a quatro atualizações por segundo.
- **Migração 004.** Índices `items_by_parent`, `items_by_depth`, `suggestions_by_target` e `operations_by_target`. Catálogos anteriores migram na abertura.
- **Visual.** Branco, cinza e preto, estilo Fusion, base de 16 px (`AGENTS.md` da pasta), larguras de coluna proporcionais à fonte, foco com borda preta de 2 px, mnemônicos, `Ctrl+1` a `Ctrl+5` e `F5`. Estados aparecem por texto, não só por cor.

Validação em Windows x64 com Python 3.14.4, PySide6 6.12.1 e pytest-qt 4.5.0: 61 testes aprovados com a suíte completa executada como usuário não elevado (`runas /trustlevel:0x20000`). Na sessão elevada, os mesmos dois testes de ACL das etapas anteriores falham pela limitação do token já registrada. Ruff aprovou lint e formatação. Os testes novos cobrem as consultas paginadas, a árvore proposta por saltos com páginas de um item, a colisão de destinos, a busca com curingas, os filtros, o histórico, a pausa com reversão e retomada sem duplicidade e a validação de regras antes da ativação. Também percorrem o fluxo completo pela janela (varredura, classificação, filtros, simulação, aprovação com prévia, ajuste e exportação), com origem idêntica e nenhum destino criado. O teste de UI-01 em massa reduzida mede páginas da árvore durante uma varredura com latência artificial de 2 ms por entrada: p95 abaixo de 500 ms e pausa atendida em menos de 1 s.

O wheel `0.1.0.dev7` foi instalado em ambiente virtual limpo, sem pacotes do sistema, com PySide6-Essentials 6.12.1 e os executáveis `reorganizator` e `reorganizator-interface`. O smoke usou a CLI instalada para varrer e a janela em modo `offscreen` para classificar, simular, aprovar todas e exportar XLSX. O catálogo ficou na versão de esquema 4, a origem fictícia ficou idêntica e nenhum diretório de destino foi criado.

Medição local de uma execução com `scripts/medir_interface.py`, em Intel de 12 núcleos, 32 GB e SSD NVMe. A massa fictícia gerada como mapa tem 300.081 pastas em 5 níveis. A importação levou 4,9 s e a classificação 88 s. Valores de p95 em 30 repetições: página da árvore atual de 0,1 a 2,0 ms; árvore proposta de 0,0 a 0,1 ms; página de propostas com e sem filtro de estado de 2,1 a 2,3 ms; filtro por texto no caminho 75 ms; busca por nome 4,3 ms. Os agregados do painel levaram 385 ms e as opções de filtro 446 ms. Eles rodam em conexão própria: com os agregados em execução contínua em paralelo, as páginas mediram até 2,7 ms. A massa é de mapa e não inclui arquivos nem uma varredura real de 300 mil itens. A medição com arquivos, provedor e usabilidade pertence à fase 7.

Limitações e próximos passos: edição de categoria por item e proposta de revisão de regra pela interface dependem de um registro de revisão de propostas no backend, ainda inexistente. Hoje a decisão é registrada sobre a operação do plano, e a taxonomia muda pelos YAMLs validados nas configurações. A homologação visual em escalas altas do Windows, com leitor de tela e por usuários da equipe, continua pendente, assim como a reconciliação incremental da etapa 2, a homologação no Google Drive virtual e o instalador Windows da fase 8. O repositório não tem pipeline de CI ou deploy configurado. A publicação desta etapa é o PR no GitHub. Não há distribuição instalável publicada.

## Etapa 5 · revisão de propostas · 2 de dezembro de 2026

- **Revisão.** A migração 005 cria `suggestion_reviews`. O analista aceita, rejeita ou corrige a categoria e o destino de uma proposta, ou registra uma proposta de revisão de regra para o administrador. A proposta das regras não muda. As decisões ficam registradas por acréscimo, com operador e horário. A última correção define categoria, departamento e destino efetivos. A última decisão entre aceitar, rejeitar e corrigir define o estado: `pendente`, `aceita`, `rejeitada` ou `corrigida`. A proposta de regra é só uma anotação e não altera as regras.
- **Validação.** Até 1.000 propostas por aceite ou rejeição. Correção e proposta de regra valem para uma proposta por vez. A categoria precisa existir na revisão de regras da classificação. O destino passa pelas mesmas regras da simulação (nome reservado, caractere inválido, fluxo alternativo, travessia, caminho absoluto, segmento longo) e pela política de exclusões. Correção sem mudança é recusada. Trocar a categoria não refaz o destino: a interface pede revisão do caminho.
- **Simulação.** `simular` usa a proposta efetiva. Rejeitadas ficam fora. Aceitas e corrigidas entram mesmo fora dos estados escolhidos, desde que tenham destino. O plano guarda a marca da última revisão (`plans.review_mark`). O resumo informa `revisoes_posteriores`, e a interface avisa que é preciso simular de novo. Operações e exportações mostram a categoria efetiva e a coluna `revisao_proposta`.
- **Interface e CLI.** A aba Classificação ganhou seleção múltipla, filtro e coluna de revisão, aceite, rejeição com confirmação, correção com escolha de categoria e destino, proposta de regra, marcação "(corrigido)" e histórico. O painel conta aceitas, corrigidas, rejeitadas e propostas de regra. A CLI ganhou `revisar`. Os filtros de categoria e departamento usam a proposta das regras, que tem índice. Sem plano, a árvore proposta do explorador mostra as regras, sem as correções.

Validação em Windows x64 com Python 3.14.4: 66 testes aprovados com a suíte executada como usuário não elevado. Ruff aprovou lint e formatação. Os testes novos cobrem o registro por acréscimo, a decisão repetida sem duplicidade, a correção com categoria e com destino, as recusas de validação, o histórico, os totais, a preservação da proposta das regras, a simulação com rejeitadas fora e destino corrigido, o aviso de plano desatualizado, a exportação, o comando `revisar` e o fluxo pela janela com a origem idêntica. O wheel `0.1.0.dev8` foi instalado em ambiente limpo. O smoke repetiu o fluxo da interface até a exportação XLSX, com catálogo na versão de esquema 5. `revisar` pela CLI instalada registrou a correção e o plano anterior passou a indicar uma revisão posterior. A origem fictícia ficou intacta.

Pendências: a homologação visual e de usabilidade com a equipe, a reconciliação incremental da etapa 2, a fase 7 com arquivos fictícios em volume e o instalador da fase 8 continuam no roadmap. Mudanças efetivas de taxonomia continuam nos YAMLs validados pelo administrador nas configurações.


## Etapa 6 · laboratório de migração · 2 de dezembro de 2026

- **Escopo.** `laboratorio-migracao preparar` cria um catálogo isolado com três arquivos gerados pela CLI, duas raízes privadas de NTFS local e um plano cadastrado. As identidades verificadas durante a criação e os SHA-256 esperados vinculam as operações aos arquivos do laboratório. O catálogo comum mantém o fluxo de simulação. A aplicação de arquivos reais continua condicionada à homologação do provedor, a backup independente e à autorização expressa.
- **Execução.** O operador aprova as operações no fluxo existente e confirma um código específico da prévia do lote. O executor verifica a versão da política, o plano, a decisão vigente, o caminho, a identidade dos diretórios, a impressão digital da origem e a ausência do destino. O Windows renomeia o arquivo pelo identificador aberto e resolve o nome no diretório de destino verificado. A renomeação recusa substituição. Não há cópia seguida de exclusão. Os diretórios do laboratório são preparados antes da execução.
- **Registro e recuperação.** A migração SQLite 006 acrescenta o vínculo do laboratório, os arquivos fictícios e o journal, preservando os catálogos anteriores. Uma trava exclusiva serializa os comandos de migração do mesmo laboratório. Cada tentativa registra a intenção em transação durável antes de mover, seguida da verificação de identidade, conteúdo e localização. A recuperação verifica os dois caminhos e registra execução recuperada, ausência de execução ou estado que exige intervenção. Ela não move arquivos. A reversão aceita uma execução confirmada ou lote com nova prévia, preserva caminhos ocupados e registra o vínculo com a ação original. O campo de sincronização é `nao_se_aplica` para NTFS local.
- **Interface.** O catálogo do laboratório pode ser aberto pela interface. A aba **Operações** mostra no histórico da operação as migrações e reversões, com estado e horário. O comando que escreve é a CLI do laboratório, documentada no [README](README.md#etapa-6--laboratório-de-migração).

**Validação local.** Windows x64 com Python 3.14.4. Pytest aprovou 80 testes,
incluindo 14 cenários da etapa 6. O MIG-01 exercitou colisão criada durante a
renomeação, destino ocupado na reversão, encerramento abrupto do processo antes
e depois da chamada nativa, controle de aprovações, troca de diretório, junção
para fora da raiz, alterações antes da leitura e confirmação de histórico
na interface Qt em modo `offscreen`. Ruff aprovou lint e formatação.

**Empacotamento.** O wheel `reorganizator_pro-0.1.0.dev9-py3-none-any.whl`
foi construído e instalado em um ambiente virtual isolado. A CLI instalada
confirmou três movimentos e três reversões no laboratório, sem tentativas
pendentes. A janela foi aberta em modo `offscreen`. O catálogo ficou no esquema
6, com `integrity_check` e `foreign_key_check` aprovados. SHA-256 do wheel:
`836be5de7307e91a0adabd26ec8f6a504b00c4d03d4bf7bf146d21f2d7e7b3fb`.

**Publicação.** O código do laboratório integra um PR sobre a branch de revisão
da etapa 5, cuja integração à base ainda está pendente. O projeto não configura
CI ou deploy. O wheel foi verificado localmente. A distribuição com instalador
Windows pertence à etapa 8. O aceite visual humano e os testes no Google Drive
continuam no roadmap.

## Etapa 7 · testes e homologação · 2 de dezembro de 2026

- **Regressão e segurança.** 83 testes aprovados sem elevação no Windows x64.
  Ruff aprovou lint e formatação. O teste adicional cobre arquivos somente
  on-line e de localidade incerta com atributos simulados, além de atalhos e
  referências nativas. O laboratório NTFS repetiu movimentos e reversões.
- **UI-01.** 300.000 itens em NTFS com arquivos fictícios. Maior p95 de
  38,57 ms entre as três consultas e pausa em 183,09 ms. A retomada conservou
  o catálogo íntegro. A janela ganhou rolagem por aba, foco visível e valores
  completos dos seletores em dicas de tela. Verificação visual no Qt Windows
  a 100% e 200%, com regressão de teclado automatizada.
- **Google Drive virtual.** Varredura de metadados concluída em subpasta
  fictícia autorizada, sem erros. Contou três arquivos, um atalho e uma pasta.
  Um ramo protegido ficou fora do catálogo. A conferência preservou os
  metadados observados. Itens somente on-line, referências e atalhos nativos
  e desconexão seguem para um ambiente isolado.
- **Publicação.** Versão `0.1.0.dev10` e wheel validados localmente. A
  entrega segue em PR sobre a branch de laboratório da etapa 6, cuja
  integração ainda está pendente. O projeto não tem CI ou deploy configurado.
  O instalador Windows e a validação em máquina limpa pertencem à etapa 8.

A [matriz de homologação](HOMOLOGACAO.md) registra evidências e comandos para
repetir a etapa. A validação com leitor de tela segue pendente.

## Comparação de varreduras · 2 de dezembro de 2026

A migração 007 grava a leitura completa de cada pasta na mesma transação dos
itens. Rodadas anteriores mantêm o catálogo e suas observações. Elas não
recebem evidência retroativa de leitura. Rodadas parciais podem ser comparadas.
Uma ausência só é confirmada quando a rodada correspondente terminou a
enumeração da pasta pai. Filhos de pasta removida, inacessível ou não
visitada ficam indeterminados. O resumo é agregado por caminho relativo e
metadados. Cada nova varredura enumera a origem novamente.

O comando `comparar` e o botão **Comparar varreduras** no Painel trabalham
com duas rodadas encerradas da mesma origem, identidade de raiz e política.
No Drive para computador, a partir da `0.1.0.dev14`, a conta substitui a
identidade de raiz, como registrado na seção seguinte de encerramento do cliente.
O [roteiro de homologação](HOMOLOGACAO.md#roteiro-de-homologação-externa) inclui
os valores esperados na comparação e a revisão por teclado.

**Validação local.** Windows x64, Python 3.14.4 e massa fictícia em NTFS.
Foram aprovados 88 testes com o token administrativo filtrado e um caminho
temporário curto. Ruff aprovou lint e formatação. A CLI do pacote retornou
os mesmos totais em JSON e CSV. O seletor e o resumo foram exercitados
pelo teclado e inspecionados no Qt Windows a 100% e 200%. O SQLite
confirmou esquema 7, integridade e chaves estrangeiras. A origem
fictícia manteve conteúdo, nomes e horário de modificação durante a
comparação.

**Pacote e publicação.** O wheel `0.1.0.dev11` foi instalado e conferido
em ambiente virtual isolado. SHA-256:
`588fca8c3b1e6b9c9d6d5e0ce46b7b9b76a120d31d0769855e58d638bfd608ec`.
A entrega segue em PR sobre a branch da Etapa 7, cujo PR está em rascunho.
O repositório segue sem CI ou deploy configurado. A verificação com Narrador,
a movimentação em Drive de teste e o instalador da Etapa 8 continuam pendentes.

**Aceite do item 1.** Em 2 de dezembro de 2026, o proprietário e único
operador confirmou a comparação das varreduras fictícias 2 e 1 no Painel.
O [registro do aceite](HOMOLOGACAO.md) encerra a revisão de inventário e
interface. O próximo item é homologar a movimentação em um Drive de teste.

## Movimentação no Drive de teste · 2 de dezembro de 2026

- **Perfil de volume.** A migração 008 acrescenta o perfil de volume à
  varredura e ao laboratório, a pasta do laboratório no Drive e a tabela de
  conferências de sincronização. Catálogos anteriores recebem os perfis
  padrão, sem mudança de comportamento.
- **Zero vínculos.** A unidade do Google Drive para computador informa zero
  vínculos por arquivo. A impressão digital aceita esse valor só quando o
  volume do handle é FAT32 com armazenamento remoto e sem vínculos físicos.
  Nos demais volumes continua valendo exatamente um vínculo. A varredura comum
  no Drive segue sem impressão digital.
- **Laboratório.** `preparar --drive` mantém catálogo, trava e cadastro em
  NTFS local. Só `origem` e `destino` vão para uma subpasta nova dentro da
  pasta autorizada. Cada abertura confere o volume e a identidade dessa
  subpasta.
- **Sincronização.** No Drive, o journal mostra `pendente` até o operador
  registrar `confirmada` ou `divergente` com `conferir-sincronizacao`. No
  NTFS local continua `nao_se_aplica`. Atende à exigência da SPEC de manter
  a confirmação no disco e a sincronização como evidências separadas.
- **Validação.** 95 testes aprovados com token administrativo filtrado e Ruff
  limpo. No Drive real, com o cliente 134.0.1.0, foram 3 movimentos
  confirmados, 1 reversão bloqueada com a origem ocupada e 2 reversões
  confirmadas. Os SHA-256 ficaram estáveis depois de 30 s de sincronização.
  Os detalhes estão na [matriz de homologação](HOMOLOGACAO.md).
- **Aceite do item 2.** A nuvem, conferida pela API do Drive com a
  autorização do operador, bateu com o disco e o journal, inclusive no
  SHA-256 dos três arquivos. A sincronização foi registrada como `confirmada`
  até a entrada 5, o que encerra o item 2.
- **Pendências.** Os itens somente
  on-line, as referências nativas e a desconexão em ambiente isolado. A
  migração real depende de backup independente e de liberação expressa.

## Drive isolado e Narrador · 2 de dezembro de 2026

- **PRs juntados.** Os PRs #8 (comparação de varreduras) e #9 (movimentação
  no Drive de teste) foram revisados e juntados na branch da Etapa 7, com
  95 testes aprovados sem elevação.
- **Drive isolado.** Uma subpasta nova da pasta fictícia 7-4F2C recebeu,
  pela API, arquivos só na nuvem, um Documento e uma Planilha Google e duas
  subpastas. A varredura não baixou o arquivo de 6 MB somente on-line, e os
  itens nativos entraram como `referencia_nativa`. O cliente apresenta todos
  os itens como `0x80`, sem atributo de localidade.
- **Queda da conexão.** Com o cliente bloqueado no firewall, a retomada e
  uma varredura nova terminaram sem erros, com a visão local. Depois da
  reconexão, a comparação apontou o arquivo criado na nuvem durante a queda.
- **Narrador.** Com o Narrador ativo, a 100% e 200%, todas as paradas de
  Tab das cinco abas expõem nome e papel, e a comparação foi feita só pelo
  teclado. Duas correções: o foco volta ao controle que iniciou a tarefa, e
  os viewports de áreas roláveis, tabelas e caixas de texto herdam o nome do
  controle.
- **Validação.** 97 testes aprovados com token administrativo filtrado.
  Ruff aprovou lint e formatação. Os detalhes estão na
  [matriz de homologação](HOMOLOGACAO.md).
- **Atalho do Drive.** O atalho criado pelo operador aparece no Windows como
  arquivo comum, com o nome, o tamanho e a data do original, e entra no
  inventário como `arquivo`. Não foi aberto nem baixado. Reconhecê-lo exige
  consultar a API do Drive ou o banco interno do cliente. Por decisão do
  operador, a `0.1.0` sai com essa limitação registrada e o reconhecimento
  fica para uma versão posterior.
- **Narrador dispensado.** O operador decidiu não fazer o aceite ouvindo o
  Narrador. A verificação pela UI Automation fica como evidência.
- **Pendências.** Encerramento do cliente no meio da varredura e
  movimentação de itens somente on-line ou nativos. O instalador fica para a Etapa 8.

## Encerramento do cliente do Drive · 2 de dezembro de 2026

- **Teste.** Com autorização do operador, o Google Drive para computador foi
  fechado pelo menu **Sair** no meio da varredura 8 da pasta isolada, que
  tinha lido só a raiz. As unidades G:, H: e I: ficaram desmontadas. A
  retomada encerrou a rodada como `parcial`, com as 2 pastas da fila como
  `indisponivel`, sem erro de execução. O catálogo seguiu íntegro.
- **Defeito encontrado.** O cliente troca o índice de arquivo das pastas a
  cada reinício (16:11, 20:11, sozinho, e 21:48 no teste). A pasta isolada
  teve as identidades `…:338`, `…:18822` e `…:331`. As três contas montadas
  têm o mesmo número de série de volume. Com isso, a comparação recusava
  rodadas do Drive feitas em sessões diferentes do cliente.
- **Correção.** A migração 009 grava em cada varredura do Drive a conta, pelo
  rótulo do volume. Ali, a comparação exige a mesma conta, o mesmo caminho e
  a mesma política. Em NTFS continua valendo a identidade da pasta raiz.
  Retomada, simulação e laboratório mantêm a exigência da identidade
  original. Novo teste cobre a pasta recriada, outra conta e rodada sem conta.
- **Verificação no Drive.** Varredura 10 completa e 11 só na raiz. Novo
  fechamento e reabertura do cliente. A retomada da 11 terminou `parcial`,
  com 2 pastas `caminho_alterado_ou_inseguro`, sem seguir com a identidade
  trocada. A varredura 12 terminou completa, e a comparação 10 → 12 deu
  13 itens sem diferenças. A comparação 9 → 12 continua recusada, porque a 9
  é anterior à migração.
- **Migração.** Por decisão do operador, a movimentação de itens só na nuvem,
  referências nativas e atalhos, e a desconexão durante uma execução ficam
  para a liberação da migração, fora da `0.1.0`. Esses itens não têm
  impressão digital na varredura comum e não chegam a um plano executável.
- **Validação.** Versão `0.1.0.dev14`, esquema 9. 98 testes aprovados com
  token administrativo filtrado. Ruff aprovou lint e formatação.
- **Integração.** Os PRs #10, #7, #6 e #5 foram juntados em cadeia, e a
  `main` recebeu as etapas 4 a 7 em `0.1.0.dev14`. Os PRs #3 e #4 foram
  encerrados como juntados, porque os commits já estavam na `main`. A árvore
  da `main` é idêntica à validada nos 98 testes. O repositório segue sem CI
  ou deploy. A publicação é a própria `main` no GitHub.
- **Próximo passo.** Etapa 8: executável Windows x64, instalador, manual e
  validação em máquina limpa (DIST-01), além da conferência de componentes e
  licenças.

## Etapa 8 · distribuição · 2 de dezembro de 2026

- **Executável.** PyInstaller 6.19.0 em modo `onedir`
  (`packaging/reorganizator.spec`), com `reorganizator.exe` e
  `reorganizator-interface.exe` sobre o mesmo runtime. As migrações SQL e
  as regras YAML entram como dados. Os módulos do laboratório de migração
  ficam fora, e o build falha se algum deles entrar. A CLI só oferece
  `laboratorio-migracao` quando esses módulos existem. Setuptools e
  packaging, presentes só no ambiente de build, também ficam fora.
- **Instalador.** Inno Setup 6 (`packaging/reorganizator.iss`), por usuário,
  sem elevação, em `%LOCALAPPDATA%\Programs\Reorganizator Pro`, Windows 10
  1809 ou posterior, x64. Atalhos para a interface, o manual e as licenças.
  A atualização troca o runtime anterior, e a desinstalação preserva o
  catálogo em `%LOCALAPPDATA%\ReorganizatorPro`.
- **Componentes e licenças.** `scripts/componentes.py` atribui cada módulo,
  DLL e arquivo de dados a uma distribuição com versão e licença revisadas.
  Divergência de versão, licença declarada, arquivo sem origem ou item
  inesperado reprova o build. A pasta `licencas` reúne os textos de cada
  componente, LGPL-3.0, GPL-3.0, as SBOMs do PySide6 e o aviso de uso do Qt
  sob LGPL, com o endereço do código-fonte.
- **Manual.** [MANUAL.md](MANUAL.md), para operadores, convertido em HTML
  pelo leitor de Markdown do Qt (`scripts/manual.py`).
- **Ambiente de build.** `scripts/empacotar.ps1` recria o ambiente com as
  versões de `packaging/requisitos-empacotamento.txt`, inclusive as
  transitivas, e recusa pacotes fora da lista.
- **Versão.** `0.1.0rc1`, candidata à `0.1.0` até o DIST-01 em máquina
  limpa.

**Validação.** 102 testes aprovados com token administrativo filtrado, 4
deles novos (CLI sem o laboratório, manual em HTML e fixação das
dependências). Ruff aprovou lint e formatação. O roteiro DIST-01
(`scripts/verificar_instalacao.ps1`) aprovou 21 de 21 verificações nesta
estação, no Windows PowerShell 5.1. A primeira execução encontrou e
corrigiu a falta do `win32timezone` no executável. Os detalhes estão na
[matriz de homologação](HOMOLOGACAO.md#distribuição--2-de-dezembro-de-2026).

**Pendências.** O DIST-01 só fecha com o roteiro em máquina limpa. O Windows
Sandbox (`scripts/testar_maquina_limpa.ps1`) está desabilitado nesta
estação, e habilitá-lo exige administrador e reinício. Antes de publicar o
instalador, falta revisar as atribuições de terceiros embutidas nas DLLs do
Qt e decidir sobre assinatura digital, sem a qual o SmartScreen avisa na
primeira execução. O instalador não foi publicado. O repositório segue sem
CI ou deploy.

## Execução em pastas reais · especificação · 3 de dezembro de 2026

**Pedido do operador.** Organizar documentos em qualquer pasta do computador,
inclusive pastas sincronizadas pelo Google Drive para computador. O operador
desligou o modo streaming e usa o espelhamento. O aplicativo precisa, além de
ler e comparar, executar a transferência: criar pastas, mover e excluir quando
for o caso.

**Decisões registradas na [SPEC](SPEC.md) versão documental 0.2.**

- Execução em qualquer raiz NTFS local, inclusive o Meu Drive espelhado.
  Streaming do Drive, drives compartilhados, rede e removíveis ficam só para
  leitura. A autorização de execução é por raiz e separada da leitura.
- Seis tipos de operação: `criar_pasta`, `mover_arquivo`, `mover_pasta`,
  `transferir_arquivo`, `excluir_arquivo` e `excluir_pasta_vazia`, com ordem
  fixa dentro do lote.
- Exclusão sempre para a Lixeira do Windows, nunca definitiva, com motivo
  registrado e aprovação separada. Item que o Windows não consegue reciclar é
  recusado. Regras só sugerem exclusões.
- Transferência entre volumes copia sem sobrescrita, confere SHA-256 dos dois
  lados e só então manda a origem à Lixeira. Não é usada como alternativa
  automática a um movimento que falhou.
- Lotes de até 500 operações por padrão, configuráveis até 5.000, no lugar do
  limite de 50 do laboratório.
- No espelho, movimento entre contas do Drive e itens nativos (`.gdoc`,
  `.gsheet`, `.gslides`, atalhos) ficam bloqueados até a homologação. A
  conferência de sincronização continua separada da confirmação no disco.
- Conferência de transferência por plano ou entre duas pastas, por caminho
  relativo e por tamanho e SHA-256, com resultado exportável.
- Manifesto do lote gravado fora da raiz antes da primeira execução e
  confirmação, pelo operador, de como recuperará os arquivos.

**Versão.** Lote apenas documental. O pacote continua em `0.1.0rc1`, sem
incremento, porque nenhum código ou artefato mudou. A especificação passou à
versão documental 0.2. A execução será entregue como `0.2.0`, com versões
`0.2.0.devN` a cada incremento.

**Incrementos propostos para a etapa 9.**

1. Perfil de volume e autorização de execução por raiz, com detecção do
   espelho do Drive e migração SQLite numerada.
2. Executor geral a partir do laboratório: `criar_pasta`, `mover_arquivo`,
   journal, recuperação e reversão sobre o catálogo comum, com a trava por
   raiz e lotes maiores (EXE-01, EXE-02, EXE-04).
3. `mover_pasta` com verificação da subárvore.
4. Exclusão para a Lixeira, restauração e sugestões de exclusão (EXE-03).
5. Conferência de transferência (EXE-06).
6. Transferência entre volumes (EXE-07).
7. Interface: execução, pausa, recuperação, reversão e conferência na aba
   **Operações**, e atualização do [manual](MANUAL.md).
8. Homologação no espelho, em pasta fictícia autorizada (EXE-05), e
   empacotamento `0.2.0` com o DIST-01.

**Pendências e pontos a confirmar.** Comportamento do cliente do Drive no
espelho ao mover, ao excluir e ao restaurar pela Lixeira do Windows
(identificador, compartilhamento e versões). Como o aplicativo identifica com
segurança uma pasta espelhada e a conta dela. Capacidade da Lixeira nas raízes
reais. O DIST-01 da `0.1.0` em máquina limpa continua pendente e independe
desta etapa.

**Validação.** Revisão dos links relativos e âncoras entre SPEC, PRD,
roadmap e instruções do projeto. Não houve mudança de código, então pytest e
Ruff não foram executados para este lote. O projeto não tem CI nem deploy, e
nada foi publicado além do push da branch.

## Etapa 9 · incremento 1 · perfil de volume e autorização por raiz · 3 de dezembro de 2026

- **Perfil do volume.** `roots.py` detecta o perfil da SPEC §3 sem abrir
  arquivos: unidade de rede, removível, sem volume próprio (`SUBST`) ou sistema
  de arquivos sem identidade ficam `somente_leitura`; FAT32 com armazenamento
  remoto e sem vínculos físicos é `drive_streaming`; NTFS fixo é `ntfs_local`
  ou `drive_espelho`. O espelho vem da configuração local do cliente
  (`%LOCALAPPDATA%\Google\DriveFS\root_preference_sqlite.db`, tabela `roots`,
  campo `last_seen_absolute_path`), lida numa cópia temporária com o WAL, para
  não disputar travas com o cliente. Cada raiz espelhada guarda a conta
  (`drive:<account_token>`). Pastas do computador sincronizadas pelo Drive
  também contam como espelho, com motivo próprio.
- **Dúvida.** Sem configuração legível, pastas `.tmp.drivedownload` ou
  `.tmp.driveupload` acima da raiz marcam indício de sincronização. A raiz fica
  NTFS local e só aceita autorização depois que o operador declara se ela é
  sincronizada. A configuração do cliente prevalece sobre a declaração. Uma raiz
  que contém um espelho (por exemplo `C:\GoogleDrive`) não aceita autorização:
  o operador escolhe o espelho ou uma pasta fora dele.
- **Migração 010.** Cria `roots` e `root_authorizations` e acrescenta
  `root_id` e `root_profile` em `scan_runs`. Toda varredura registra ou atualiza
  a raiz e grava o perfil. A autorização é por acréscimo, com operador, horário
  e forma de recuperação (`backup_independente`, `lixeira_drive` só no espelho,
  ou `outro` com descrição), atendendo à confirmação da SPEC §8.2. Ela guarda
  perfil, conta, identidade da pasta e volume. Se a conferência seguinte
  encontrar outro valor, o estado passa a `invalidada`. `check_execution`
  confere a raiz no disco e exige autorização vigente. É o ponto que o executor
  do incremento 2 vai chamar.
- **Exclusões.** Na varredura de uma raiz espelhada, `.tmp.drivedownload` e
  `.tmp.driveupload` ficam fora com o motivo `temporario_do_drive`. A política
  passou à versão 2. Varreduras anteriores não alimentam simulação nem hash e
  precisam ser refeitas.
- **CLI e interface.** `raizes listar | registrar | conferir | autorizar |
  revogar | declarar`. A confirmação da varredura mostra o perfil detectado. A
  aba **Configurações** ganhou o grupo "Raízes e autorização de execução", com
  registro, conferência no disco, autorização com a forma de recuperação,
  revogação e declaração de sincronização.
- `windows_key` passou de `planning/paths.py` para `windows.py`, para que
  `roots.py` não dependa do planejamento.

**Versão.** `0.2.0.dev1`. A `0.1.0rc1` continua sendo a candidata distribuída.

**Validação.** 121 testes aprovados nesta sessão, 19 deles novos: tabela de
perfis, espelho pela configuração (caixa, prefixo de nome, pasta do
computador, raiz que contém espelho), indício pelas temporárias, leitura da
configuração com linhas ainda no WAL e sem alterar o original, configuração
ausente ou corrompida, autorização, revogação, invalidação por perfil, por
conta e por troca da pasta, recusa nos perfis só de leitura, declaração de
sincronização, exclusão das temporárias na varredura, CLI e interface. Ruff
aprovou lint e formatação. Conferência somente leitura nesta estação, sem
catálogo: a pasta fictícia autorizada no espelho foi detectada como espelho do
Meu Drive com conta, `C:\GoogleDrive` como NTFS local que contém espelho,
`C:\PROJETOS` como NTFS local e `H:` como streaming. Nenhuma pasta real foi
registrada nem autorizada. O projeto segue sem CI ou deploy.

**Próximo passo.** Incremento 2: executor geral sobre o catálogo comum, com
`criar_pasta` e `mover_arquivo`, journal, recuperação, reversão, trava por raiz
e lotes de até 500 operações, chamando `check_execution` para origem e
destino.

## Etapa 9 · incremento 2 · executor de pastas e arquivos · 3 de dezembro de 2026

- **Executor.** `execution.py` executa planos aprovados nas raízes
  autorizadas, com `criar_pasta` e `mover_arquivo`. As pastas a criar não são
  linhas do plano: saem das dependências das operações aprovadas do lote e
  entram antes dos movimentos, das mais rasas para as mais profundas. Uma
  operação cuja pasta falhou fica bloqueada com `dependencia_falhou`. Pastas de
  operações `diretorio` continuam fora (`mover_pasta_indisponivel`) até o
  incremento 3.
- **Prévia e código.** `preview` revalida o plano, confere as duas raízes no
  disco (`check_execution`) e mostra contagens por tipo, bytes, riscos de
  sincronização, bloqueadas por motivo e o código de confirmação do lote.
  `execute` recalcula tudo e só começa se o código conferir. Lote padrão de 500
  operações aprovadas, configurável até 5.000. As pastas a criar acompanham as
  operações e não entram nessa conta.
- **Antes de cada escrita** (SPEC §8.4): dependências concluídas, autorização
  ainda vigente no catálogo, aprovação igual à do lote, origem com a mesma
  impressão digital aberta sem compartilhar exclusão, caminho real igual ao
  conferido, destino livre e origem e destino no mesmo volume. A raiz é
  ancorada pela identidade em cada abertura de pasta. Arquivo aberto por outro
  programa fica `arquivo_em_uso`. O código original do Windows passou a ser
  guardado nas exceções de `windows.py` para isso.
- **Journal.** Migração 011 com `executions`, `execution_items`, `journal` e
  `execution_sync_checks`. O `journal` generaliza o do laboratório para os seis
  tipos, com caminhos absolutos, identidades das pastas e impressões digitais
  antes e depois. Intenção e confirmação são COMMITs separados com
  `synchronous = EXTRA`. Uma pasta que já existia vira `ja_existia` e nunca é
  removida na reversão.
- **Manifesto.** Gravado com `fsync` em `execucoes\<lote>.json`, na pasta
  protegida do catálogo, antes da primeira escrita. O lote é recusado se o
  catálogo estiver dentro de uma das raízes.
- **Trava por raiz.** Arquivo `travas\raiz-<id>.lock` aberto sem
  compartilhamento enquanto o lote, a retomada, a recuperação, o cancelamento
  ou a reversão rodam. O Windows libera a trava se o processo morrer. Um lote
  `em_andamento` sem trava é um lote interrompido, e nenhum outro começa nas
  mesmas raízes até ele ser retomado ou cancelado.
- **Recuperação e retomada.** `recover` confere as tentativas em aberto sem
  escrever: destino com a mesma identidade e origem ausente vira `recuperada`;
  origem com a mesma identidade vira `nao_executada` e o item volta à fila; o
  resto fica em `intervencao`. Difere do laboratório num ponto: origem intacta
  com destino ocupado por outro item também é `nao_executada`, porque o índice
  do arquivo é único no volume. `resume` recupera e continua do primeiro item
  pendente. `control`, chamado entre operações, pausa ou cancela depois da
  chamada em curso.
- **Reversão** por lote ou por entradas, com prévia e código: arquivos voltam
  pelo mesmo caminho seguro, da última escrita para a primeira, e pastas
  criadas pelo lote saem só se estiverem vazias. A exclusão da pasta usa a
  marcação de exclusão no próprio handle, que o NTFS recusa se houver filho
  (`pasta_nao_vazia`).
- **Drive espelhado.** Lote numa raiz espelhada exige confirmar que não há
  envios pendentes; o journal fica com sincronização `pendente` até
  `conferir-sincronizacao`. Movimento entre contas do Drive fica bloqueado e
  sair ou entrar no espelho aparece como risco `atravessa_sincronizacao`.
  Itens nativos já ficam fora do plano desde o inventário. O executor recusa de
  novo pela extensão.
- **CLI.** `execucao previa | executar | retomar | cancelar | recuperar |
  reverter | situacao | journal | conferir-sincronizacao`. A interface fica
  para o incremento 7.
- **Empacotamento.** `planning.migration_windows` saiu da lista de exclusões
  do PyInstaller, porque o executor usa as primitivas de disco dele. O
  laboratório continua fora. O verificador de instalação passou a conferir a
  migração 011.

**Versão.** `0.2.0.dev2`.

**Validação.** 131 testes aprovados, 10 novos em `tests/test_execution.py`:
ordem e profundidade das pastas, árvore final igual à proposta e reversão até a
árvore original; renomear na mesma pasta, subir para a pasta-mãe e descer para
uma subpasta nova; código errado, raiz sem autorização, trava ocupada e
revogação no meio do lote; origem alterada, arquivo aberto e destino ocupado
injetados entre a aprovação e a escrita, sem journal nem escrita; pasta
ocupada por arquivo bloqueando os dependentes; interrupção depois e antes da
renomeação, recuperação e retomada sem repetir movimento; pausa, cancelamento
e lote seguinte só com os movimentos restantes; espelho com envios pendentes e
conferência da nuvem; destino fora do espelho e em outra conta; CLI com
reversão que preserva pastas que receberam arquivos. Ruff aprovou lint e
formatação. Medição local em NTFS nesta estação: 480 arquivos em 527
pastas novas (1.007 itens) levaram 0,5 s de prévia, 32 s de execução (cerca de
32 ms por item) e 31 s de reversão. Quase todo o tempo é COMMIT durável do
journal. A medição dos 5.000 itens do EXE-01 fica para a homologação.

**Próximo passo.** Incremento 3: `mover_pasta`, com enumeração da subárvore
comparada à última varredura e bloqueio por ponto de nova análise, ramo
excluído ou acesso incerto.

## Etapa 9 · incremento 3 · mover_pasta · 4 de dezembro de 2026

- **Executor.** `execution.py` passou a executar `mover_pasta`. Operações
  `diretorio` aprovadas entram no lote depois das pastas a criar e antes dos
  arquivos, como manda a SPEC §8.3. O motivo `mover_pasta_indisponivel` deixou
  de existir. Não houve migração: o journal da 011 já aceitava o tipo.
- **Subárvore no catálogo.** `_catalog_subtree` lê a pasta e os descendentes na
  varredura do plano. Recusa ponto de nova análise
  (`ponto_reanalise_na_subarvore`), pasta cuja listagem falhou
  (`acesso_incerto`), arquivo sem impressão digital, inclusive atalhos `.lnk` e
  `.url` (`identidade_nao_confirmada`), e, no espelho, item nativo do Drive
  (`item_nativo_do_drive`). A impressão digital da subárvore entra no código de
  confirmação e no manifesto, com a contagem de itens contidos.
- **Subárvore no disco.** `_verify_subtree` enumera a pasta ancorada na raiz,
  sem abrir conteúdo, e compara nomes exatos, contagem, impressão digital de
  cada arquivo e data e atributos de cada pasta. Nome da política de exclusões,
  ou temporária do Drive no espelho, vira `ramo_excluido`. Qualquer outra
  diferença vira `subarvore_alterada`. A conferência roda na prévia e de novo
  imediatamente antes da escrita.
- **Escrita.** A pasta é aberta com `DELETE` depois da enumeração, porque esse
  handle impede outras aberturas sem `FILE_SHARE_DELETE` dentro dela. Com ele
  aberto, o executor confere identidade, data e atributos da pasta, destino
  livre e mesmo volume, grava a intenção e renomeia pelo handle, sem
  substituição, no pai de destino aberto com `FILE_ADD_SUBDIRECTORY`. O journal
  guarda a identidade da pasta. Ela não muda com a renomeação. O NTFS recusa
  renomear uma pasta que tem arquivo aberto dentro, e o executor registra isso
  como `pasta_em_uso`, sem mover nada.
- **Recuperação e reversão.** A recuperação compara a identidade da pasta nos
  dois caminhos, como faz com arquivos. A reversão devolve a pasta só se a
  subárvore continuar igual à varredura. Se algo chegou depois, a pasta fica no
  destino, e as pastas criadas que a contêm ficam com `pasta_nao_vazia`.
- **Prévia.** `operacoes` mostra sempre os três tipos. `itens_nas_pastas_movidas`
  soma o conteúdo, cada item `mover_pasta` traz `itens_contidos`, e `bytes`
  inclui o conteúdo das pastas. A reversão mostra `pastas_movidas`.
- **Risco residual.** Um filho que mudar entre a enumeração e a renomeação, em
  nível abaixo dos filhos diretos, vai junto com a pasta. Nada é substituído
  nem apagado, mas a conferência de transferência (incremento 5) é a evidência
  depois do lote.

**Versão.** `0.2.0.dev3`.

**Validação.** 143 testes aprovados, 12 deles novos em `tests/test_execution.py`:
pasta inteira movida com subpasta vazia e reversão até a árvore original; prévia
bloqueada por ramo excluído, junção, listagem ausente, arquivo acrescentado,
alterado ou removido numa subpasta; mudança na subárvore entre a criação das
pastas e o movimento, sem journal do movimento; arquivo aberto dentro
(`pasta_em_uso`); interrupção antes e depois da renomeação, recuperação,
retomada sem repetir e reversão do estado recuperado; reversão recusada depois
de um arquivo novo; item nativo numa pasta do espelho. A suíte completa rodou
como usuário comum (`runas /trustlevel:0x20000`), porque os dois testes de ACL
do inventário não valem na sessão elevada. Ruff aprovou lint e formatação.
Medição local em NTFS: pasta com 2.046 itens (2.001 arquivos em 42 pastas)
levou 0,3 s de prévia, 0,6 s de execução, com duas enumerações, e 0,3 s de
reversão.

**Limitações.** Uma pasta só chega ao plano por sugestão de classificação com
tipo `diretorio`. Se a pasta e os arquivos dela estiverem no mesmo plano, todos
ficam com `movimento_encadeado`, mesmo depois de rejeitar um dos lados. A
escolha direta de "mover esta pasta inteira" pelo operador fica para o
incremento 7, junto com a interface.

**Próximo passo.** Incremento 4: exclusão para a Lixeira, restauração e
sugestões de exclusão (EXE-03).

## Etapa 9 · incremento 4 · exclusão pela Lixeira · 4 de dezembro de 2026

- **Lixeira.** `recycle.py` envia um arquivo ou uma pasta vazia à Lixeira pelo
  `IFileOperation` do Windows, chamado por ctypes, com `FOFX_RECYCLEONDELETE` e
  `FOFX_EARLYFAILURE`. O receptor de progresso também é ctypes, porque o
  pywin32 não registra a interface. Imediatamente antes da exclusão, ele cancela
  se o Windows indicar que não vai reciclar o item (sem
  `TSF_DELETE_RECYCLE_IF_POSSIBLE`) e roda a última conferência do executor. O
  item recusado fica no lugar. O receptor devolve a entrada `$R` criada, e o
  índice `$I` é lido para conferir o caminho original. Nada é excluído
  definitivamente.
- **Capacidade.** Antes do envio, o executor lê no registro do usuário a
  configuração da Lixeira do volume (`BitBucket\Volume`). Lixeira desligada vira
  `lixeira_desativada`, e item maior que o máximo vira `maior_que_a_lixeira`. As
  duas conferências rodam na prévia e de novo antes da escrita.
- **Migração 012.** Cria `deletions`, `deletion_conflicts` e
  `deletion_reviews`. Acrescenta a impressão digital das exclusões em `plans` e
  a exclusão e a aprovação dela em `execution_items` e no `journal`. O journal
  também ganhou a coluna `recycle_entry`. Na exclusão, o destino é a pasta da
  Lixeira do usuário no volume, e a identidade do pai é a da raiz do volume.
- **Sugestões.** `planning/deletions.py` sugere resíduos pelos padrões da
  revisão de regras do plano, cópias exatas pelo SHA-256 já calculado em
  `duplicidades --calcular-hash` e pastas cujo conteúdo conhecido sai inteiro
  com as demais operações e exclusões, das mais fundas para as mais rasas. A
  cópia exata só é sugerida dentro do mesmo cliente. Fica a que o plano
  organiza e, depois dela, a mais rasa. O operador também marca itens com
  motivo escrito. Sugerir nunca aprova.
- **Revalidação e aprovação.** Cada exclusão tem conflitos, situação e
  impressão digital próprios, recalculados junto com o plano sem mudar a
  revisão das movimentações. Bloqueiam: item com movimento ou dentro de pasta
  movida, pasta que recebe itens do plano, conteúdo que permanece, item da
  política de exclusões, cópia não confirmada, alterada ou também excluída, e
  resíduo que não casa mais com o padrão. A aprovação é separada da das
  movimentações, com a lista, os bytes e a contagem por motivo, e um código
  `revisao_exclusoes`. Rejeitar uma exclusão revalida as demais.
- **Executor.** As exclusões aprovadas entram no lote depois dos movimentos:
  arquivos primeiro e depois pastas, das mais fundas para as mais rasas. Uma
  seleção só de operações não leva exclusões. Antes da intenção e de novo
  dentro do receptor, o executor confere a identidade do item e, na cópia
  exata, a cópia mantida onde ela estiver agora, inclusive no destino já
  movido pelo lote. A pasta só vai se a enumeração a encontrar vazia
  (`pasta_nao_vazia`). Se um filho chegar entre a enumeração e o envio, a
  entrada fica em `intervencao` com `pasta_recebeu_filho`. No espelho, a prévia
  mostra o risco `exclusao_no_espelho`.
- **Recuperação e reversão.** Origem intacta vira `nao_executada`. Origem
  ausente com a entrada achada na Lixeira, pelo journal ou pelo índice, vira
  `recuperada`. A reversão restaura renomeando a entrada pelo handle, sem
  substituir, só se a entrada continuar com a mesma identidade, o índice
  apontar para o caminho original, a pasta de origem for a mesma e o caminho
  estiver livre. Depois apaga o índice `$I`, que não guarda conteúdo. Entrada
  que saiu da Lixeira fica `lixeira_esvaziada`, e a prévia da reversão avisa.
- **CLI.** `exclusoes sugerir | marcar | listar | aprovar | rejeitar` e
  `--exclusoes` em `execucao previa` e `execucao executar`. O verificador de
  instalação passou a conferir a migração 012. A interface fica para o
  incremento 7.

**Versão.** `0.2.0.dev4`.

**Validação.** 155 testes aprovados, 12 deles novos em
`tests/test_deletions.py`: sugestão de resíduo, cópia exata e três pastas que
esvaziam, sem duplicar ao repetir; aprovação separada, código errado, seleção
só de movimentações e rejeição que bloqueia as pastas da cópia; marcação com
motivo; lote com exclusões depois dos movimentos, entradas no journal e índice
conferido, e restauração até a árvore original sem deixar entrada nem índice;
pasta que recebe um filho antes do envio; capacidade menor que o item, Lixeira
desligada e recusa do Windows na hora, com o item no lugar; item alterado
dentro do receptor do shell; cópia mantida alterada no destino; restauração
recusada depois de a entrada sair da Lixeira; interrupção antes e depois do
envio, recuperação, retomada e reversão; CLI completa. Os testes usam a
Lixeira real do usuário com arquivos fictícios e apagam ao final as entradas
que criaram, conferindo antes que o índice aponta para a pasta temporária do
teste. A suíte completa rodou como usuário comum
(`runas /trustlevel:0x20000`). Ruff aprovou lint e formatação.

**Limitações.** A recusa do Windows para um item grande demais para a Lixeira
foi testada simulando a recusa. O caso real, num volume com Lixeira pequena,
ainda não foi reproduzido. A configuração de capacidade do registro é
conferida antes e cobre o caso comum. `origem_ja_transferida` fica bloqueada
com `conferencia_indisponivel` até a conferência de transferência do
incremento 5.

**Próximo passo.** Incremento 5: conferência de transferência (EXE-06).

## Etapa 9 · incremento 5 · conferência de transferência · 4 de dezembro de 2026

- **Módulo.** `transfer.py` compara duas varreduras encerradas do catálogo e
  grava o resultado. É somente leitura: o disco só é consultado por metadados
  e, para o SHA-256, pela leitura do conteúdo com `verified_file`, que recusa
  arquivo cuja impressão digital mudou depois da varredura.
- **Entre duas pastas.** `conferencia pastas ORIGEM DESTINO` varre as duas
  agora e confere (`conferencia varreduras` usa duas varreduras já
  encerradas). Os arquivos são emparelhados pelo caminho relativo, sem
  diferenciar caixa. Para o que não emparelhar, a busca é por tamanho e SHA-256
  em qualquer lugar do destino, o que acha itens renomeados ou reorganizados.
  "Presente igual" exige o SHA-256 igual dos dois lados. Tamanho diferente
  basta para "presente com conteúdo diferente". Pastas com conteúdo são
  conferidas pelos arquivos. Só a pasta vazia aparece como item. Arquivos do
  destino que nenhum item da origem reivindicou ficam "só no destino". Origem
  e destino não podem estar uma dentro da outra.
- **Depois de um lote.** `conferencia lote EXECUCAO` varre de novo as raízes do
  plano e confere cada escrita confirmada e não revertida do journal. O arquivo
  movido precisa estar no destino com a mesma identidade estável (a data de
  alteração de metadados muda com a renomeação) ou, sem ela, com o mesmo
  SHA-256 que a varredura do plano calculou. A origem precisa ter sumido. A
  pasta movida confere a pasta e cada arquivo da subárvore da varredura do
  plano. As exclusões conferem a ausência na origem e a entrada da Lixeira
  gravada no journal. Itens que continuam diretamente nas pastas de onde o
  lote tirou algo ficam como "ficou para trás", com o motivo
  `sem_operacao_no_plano`, `operacao_nao_executada` ou `operacao_revertida`.
  A conferência recusa lote com tentativa `pendente` e varredura iniciada
  antes da última escrita.
- **Resultados.** Além das quatro classes da SPEC §8.8 (presente igual,
  presente com conteúdo diferente, ausente no destino e só no destino), a
  conferência usa `ficou_para_tras`, `origem_ainda_presente`, `na_lixeira` e
  `nao_conferido`. Decisão: quando falta evidência (orçamento de leitura,
  arquivo sem conteúdo local, alterado depois da varredura, listagem que falhou
  ou varredura parcial), o item fica `nao_conferido`, com o motivo, em vez de
  ser contado como igual ou ausente. A conferência só é `completa` com as duas
  varreduras completas e nenhum item não conferido. A ausência só é afirmada
  quando a pasta mãe foi listada.
- **Hash.** Orçamento padrão de 4 GiB e 5.000 arquivos lidos por conferência,
  ajustável por `--limite-bytes` e `--limite-arquivos`. O hash fica em
  `file_hashes` e é reaproveitado por outra varredura do mesmo arquivo sem
  alteração, pela impressão digital, que inclui o volume, o índice do arquivo,
  as datas e o tamanho.
- **Migração 013.** Cria `transfer_checks` e `transfer_check_items` e o índice
  `hashes_by_fingerprint`. O verificador de instalação passou a conferir a 013.
- **Consulta e exportação.** `conferencia resumo | itens | listar | exportar`.
  A exportação em CSV, JSON ou XLSX usa a mesma gravação protegida do plano,
  agora separada em `_output_path` e `_write_private`, fora das raízes
  conferidas, com nomes protegidos ocultos e fórmulas neutralizadas. A CLI sai
  com código 1 quando a conferência acusa problema ou fica incompleta.
- **Origem já transferida.** `exclusoes transferidas PLANO --conferencia ID`
  sugere `excluir_arquivo` com o motivo `origem_ja_transferida` para os
  arquivos presentes iguais por SHA-256 de uma conferência entre pastas cuja
  origem fica na raiz de origem do plano, com a mesma impressão digital da
  varredura do plano. A conferência de lote não sustenta exclusão. A
  revalidação confere no disco a cópia do destino com a impressão digital da
  conferência (`destino_alterado`, `destino_ausente`, `destino_inacessivel`) e
  bloqueia cópia dentro do plano (`destino_no_plano`, `destino_excluido`) ou
  conferência que não confirma mais (`conferencia_nao_confirmada`,
  `conferencia_desatualizada`). Uma cópia alterada só volta a valer com nova
  conferência. O executor repete a conferência da cópia antes da intenção e
  dentro do receptor da Lixeira, como faz com a cópia mantida. A prévia e o
  manifesto mostram `destino_conferido`. A aprovação continua separada.

**Versão.** `0.2.0.dev5`.

**Validação.** 165 testes aprovados com a suíte completa rodando como usuário comum (`runas /trustlevel:0x20000`). Ruff aprovou lint e formatação. Os 10 testes
novos de `tests/test_transfer.py` cobrem os casos do EXE-06: cópia manual
incompleta, arquivo renomeado no destino, mesmo nome e mesmo tamanho com
conteúdo diferente, tamanho diferente, pasta vazia ausente e arquivo só no
destino, com fotografia de origem e destino antes e depois (INV-02); sem
orçamento, nenhum item vira igual e o hash é reaproveitado numa nova
varredura; destino alterado depois da varredura fica não conferido; pastas
sobrepostas recusadas; lote conferido por identidade, pastas criadas e
arquivo fora do plano como "ficou para trás"; destino apagado e destino com o
mesmo tamanho e outro conteúdo depois do lote; exclusão da origem já
transferida aprovada à parte e enviada à Lixeira, bloqueada quando a cópia
muda e recusada pelo executor quando a cópia muda depois da prévia;
conferência de lote recusada como base de exclusão; CLI com consulta e
exportação nos três formatos. A fotografia ignora o bit `0x10000000`, que o
Windows tira da pasta vazia na primeira enumeração, inclusive a do próprio
`os.walk` do teste.

**Limitações.** "Ficou para trás" olha só os filhos diretos das pastas de onde
o lote tirou itens. A conferência de lote não lista "só no destino", porque o
destino costuma ter conteúdo anterior. Itens sem conteúdo comparável (atalhos,
referências nativas do Drive e pontos de nova análise) só emparelham pelo
caminho e, sem ele, contam como ausentes. A interface fica para o incremento 7.

**Próximo passo.** Incremento 6: transferência entre volumes (EXE-07).

## Etapa 9 · incremento 6 · transferência entre volumes · 5 de dezembro de 2026

Branch `etapa-9-transferencia`, empilhado sobre a especificação consolidada
(`especificacao-execucao-real`, PR #12).

- **Prévia.** Quando as raízes de origem e destino estão em volumes diferentes,
  o movimento de arquivo vira `transferir_arquivo`. A prévia mostra
  `transferencias` (arquivos, bytes e espaço livre no destino) e bloqueia
  `pasta_entre_volumes` (mover pasta inteira entre volumes fica fora desta
  versão), `espaco_insuficiente_no_destino`, `volume_sem_identidade`,
  `entre_contas_do_drive` e a origem que não caberia na Lixeira do seu volume.
- **Sequência.** Abre a origem sem escritores e com `DELETE`, o que recusa já
  aqui arquivo aberto por outro programa (`arquivo_em_uso`), confere a
  impressão digital da varredura e grava a intenção durável. Cria a cópia com
  `CREATE_NEW` e grava logo a identidade dela (`copy_identity`), copia lendo e
  calculando o SHA-256 da origem, leva à cópia as datas de criação e de
  modificação exatas (em unidades de 100 ns, por
  `SetFileInformationByHandle`, porque o `SetFileTime` do pywin32 perde a fração
  abaixo do milissegundo) e faz `FlushFileBuffers`. Depois relê a cópia sem
  escritores e confere tamanho, data de modificação e SHA-256. Só com tudo igual
  grava `sha256` e a impressão da cópia no journal e manda a origem para a
  Lixeira, com a última conferência da origem e da cópia dentro do receptor.
  Cópia divergente vai para a Lixeira do destino e o item termina
  `nao_executada` com `copia_divergente`. A origem nunca é tocada.
- **Recuperação.** Origem presente: nada foi transferido. A cópia que o
  executor criou, parcial ou conferida, vai para a Lixeira, e só ela (confere
  `copy_identity`). Origem ausente: só fica `recuperada` com `sha256` gravado,
  a cópia intacta e a origem achada na Lixeira. Fora disso, `intervencao`.
- **Reversão.** Devolve a origem da Lixeira por renomeação pelo identificador e
  manda a cópia para a Lixeira do destino. A entrada da cópia fica no journal
  da reversão.
- **Migração 014.** Acrescenta `copy_identity` e `sha256` ao `journal`. O
  verificador de instalação passou a conferir a 014. A conferência de lote do
  incremento 5 usa o `sha256` do journal para confirmar a cópia.
- **Lixeira menor que o item (resolve a limitação do incremento 4).** No disco
  virtual de teste, com a Lixeira do volume em 1 MB, o Windows marcou
  `TSF_DELETE_RECYCLE_IF_POSSIBLE` para um arquivo de 2 MB e, com
  `FOF_NOCONFIRMATION`, o apagou em definitivo. O receptor passou a comparar,
  no `PreDeleteItem`, o tamanho do item com o máximo da Lixeira do volume
  (`MaxCapacity` do registro ou, sem ele, 5% do volume) e aborta com
  `maior_que_a_lixeira`. O item fica no lugar. Reproduzido antes e depois da
  correção.

**Versão.** `0.2.0.dev6`.

**Validação.** Os 7 testes novos de `tests/test_volumes.py` precisam de um
segundo volume NTFS, indicado em `REORGANIZATOR_VOLUME_TESTE`; sem ele, são
pulados. Rodaram num VHDX de 1 GB montado só para o teste e desmontado e
apagado depois. Cobrem: transferência completa com prévia, SHA-256 e entradas
da Lixeira no journal, datas exatas, conferência de lote toda igual e reversão
que devolve a árvore; falha no meio da cópia (origem intacta, cópia parcial na
Lixeira do destino); cópia corrompida antes da conferência, com o mesmo
tamanho e a mesma data (`copia_divergente`, origem intacta); interrupção antes
e depois do envio da origem à Lixeira, com recuperação e retomada sem perda;
origem alterada, origem aberta e destino ocupado durante o lote, recusados sem
cópia; e a recusa real de item maior que a Lixeira. Os testes apagam as
entradas que criaram na Lixeira depois de conferir que o original era deles.
Suíte completa: 172 testes aprovados, nenhum pulado, rodando como usuário
comum (`runas /trustlevel:0x20000`) com o volume de teste ligado. Ruff
aprovou lint e formatação.

**Limitações.** Mover pasta inteira entre volumes continua bloqueado
(`pasta_entre_volumes`). A transferência copia só o conteúdo principal e as
datas: fluxos alternativos, ACL explícita e atributos estendidos não vão para
a cópia. Transferência entre contas do Drive fica bloqueada. A interface fica
para o incremento 7.

**Próximo passo.** Incremento 7: execução na interface.

## Etapa 9 · incremento 7 · execução na interface · 5 de dezembro de 2026

Branch `etapa-9-interface`, sobre `especificacao-execucao-real` (PR #12), que
já recebeu o incremento 6 (PR #18).

- **Aba Execução.** Fica entre Operações e Conferência e usa as mesmas funções
  da CLI, pela conexão de trabalho.
  - **Exclusões.** Sugerir, marcar com motivo, aprovar a seleção ou todas e
    rejeitar a seleção. A aprovação mostra a lista e o volume para a Lixeira
    antes de gravar e é separada das movimentações (SPEC §8.5).
  - **Prévia e execução do lote.** Mostra contagens por tipo, bytes, itens
    dentro das pastas movidas, transferências entre volumes com o espaço livre
    no destino, o que vai para a Lixeira por motivo, riscos, bloqueadas, o que
    fica para o próximo lote e o código de confirmação. Só executa depois da
    confirmação. No espelho do Drive, pede também a confirmação de que não há
    envios pendentes. O tamanho do lote vai de 1 a 5.000 (padrão 500).
  - **Pausar e cancelar.** Ficam ativos só durante o lote e agem antes da
    próxima operação: a em curso sempre termina. Pausar usa o mesmo sinal da
    varredura, então fechar a janela também pausa. O andamento mostra quantos
    itens já começaram.
  - **Lotes executados.** Tabela por plano com estado, concluídas, bloqueadas,
    falhas, pendentes, revertidas, tentativas em aberto e sincronização. Os
    detalhes trazem operador, horários, manifesto, itens não executados com o
    motivo e as 50 primeiras entradas do journal. Os botões do lote
    selecionado seguem o estado dele: retomar e cancelar para lote pausado ou
    interrompido; recuperar com tentativas em aberto; reverter, com prévia e
    código, para lote encerrado ou pausado; registrar a sincronização só no
    espelho; conferir a transferência.
- **Aba Conferência.** Confere duas pastas quaisquer (varre as duas) ou o lote
  escolhido na aba Execução. Lista as conferências, mostra o resumo por
  resultado com volume e pendências, pagina os itens com filtro por resultado,
  exporta em CSV, JSON ou XLSX e sugere, no plano escolhido, a exclusão da
  origem já transferida, que ainda precisa de aprovação.
- **Janela.** O aviso do topo diz que só a aba Execução escreve no disco.
  `Ctrl+1` a `Ctrl+7` trocam de aba. As fileiras de botões cabem a 200% (940 ×
  490 lógicos) sem rolagem horizontal, conferido por captura. Os atalhos com
  Alt não repetem letras na mesma aba nem as do seletor de contexto.
- **Fora da interface.** `ui/jobs.py` ganhou as tarefas de exclusão, lote e
  conferência. O controle do lote junta pausa, cancelamento e andamento no
  `control` do executor. Nenhuma regra nova no domínio.

**Versão.** `0.2.0.dev7`.

**Validação.** 4 testes novos em `tests/test_execution_interface.py`, todos
pela janela em modo `offscreen`:
- exclusões sugeridas e aprovadas com a lista na prévia, lote executado com
  movimentos e envio à Lixeira, conferência do lote sem problemas na aba
  Conferência e reversão que devolve a árvore original;
- pausa e cancelamento clicados durante o lote, parametrizados: só o primeiro
  item é executado; o pausado retoma até concluir, e o cancelado fica com o
  resto cancelado e é revertido até a árvore original;
- conferência entre duas pastas com igual, diferente, ausente e só no destino,
  filtro por resultado e exportação CSV, sem alterar as pastas.

Os testes de interface anteriores continuam aprovados com as duas abas novas.
Suíte completa: 169 testes aprovados e 7 pulados, rodando como usuário comum
(`runas /trustlevel:0x20000`). Os pulados são os de `tests/test_volumes.py`,
que precisam do segundo volume NTFS. O incremento não altera a transferência
entre volumes, aprovada no incremento 6. Ruff aprovou lint e formatação. O
repositório segue sem CI ou deploy: a validação é local.

**Limitações.** O manual do usuário continua o da `0.1.0`, que não executa. Ele
será revisto para a `0.2.0`, junto com a homologação. A escolha direta de
"mover esta pasta inteira" pelo operador e o journal completo paginado na tela
ficam para depois (a CLI mostra o journal inteiro). A homologação visual em
escala alta com leitor de tela continua pendente.

**Próximo passo.** Homologação no espelho do Drive (EXE-05), na pasta fictícia
autorizada, conduzida pelo operador, e depois DIST-01 com a `0.2.0`.

## Integração da pilha na `main` · 11 de dezembro de 2026

Os PRs empilhados foram integrados na `main`, nesta ordem e com merge commit:
#11 (etapa 8, distribuição), #12 (especificação da execução, versão
documental 0.2) e #19 (etapa 9, incrementos 1 a 7). A `main` fica em
`0.2.0.dev7`. O merge só junta o código: nada foi empacotado nem executado em
pastas reais.

**Validação antes do merge**, na ponta da pilha (`2c2883b`): suíte completa
com 167 aprovados, 7 pulados e 2 falhas na sessão elevada. As 2 falhas são os
testes de ACL de `tests/test_inventory.py`, e esse arquivo passou inteiro (24
aprovados) como usuário comum (`runas /trustlevel:0x20000`). Ruff aprovou lint
e formatação. O repositório segue sem CI ou deploy.

**Daqui em diante.** Cada incremento sai da `main` e volta para ela por PR
assim que for validado, sem empilhar. A homologação condiciona o lançamento,
não o merge.

**Próximo passo.** Incremento 8: homologação no espelho do Drive (EXE-05), na
pasta fictícia autorizada, conduzida pelo operador. Depois, o pacote `0.2.0`
com o DIST-01, que inclui o teste em máquina limpa ainda pendente da etapa 8.

## Interface local · 0.2.0.dev8 · 20 de dezembro de 2026

Implementada a proposta aprovada para a janela PySide6. A barra de título
usa a versão do pacote. A navegação lateral preserva os sete atalhos existentes
e acrescenta Inventário (Ctrl+8) e Duplicidades (Ctrl+9). Visão geral exibe
as últimas três origens, contagens e a próxima ação. A revisão abre o filtro
Pendente e conta propostas de arquivos e pastas sem decisão, inclusive as de
alta confiança. A consulta de duplicidades mostra grupos paginados. Calcular
hash continua sendo uma ação explícita. As proteções da execução foram mantidas.

Em Configurações → Tema, Claro e Escuro são aplicados imediatamente.
O padrão inicial é Claro. A preferência fica fora do catálogo, em
`%LOCALAPPDATA%\ReorganizatorPro-Interface\tema.txt`. No teste inicial, o Windows
bloqueou a substituição do arquivo na pasta pai do catálogo aberto. A pasta
própria permitiu a troca de tema e a recuperação da escolha ao reabrir.
O conflito de Alt+L no Explorador também foi corrigido.

O iniciador `Abrir-local.cmd` usa o ambiente .venv e o catálogo isolado
`%LOCALAPPDATA%\ReorganizatorPro-Dev8-Local`. A abertura foi conferida pelo
título e pela resposta da janela. Conferidos os dois temas com dados fictícios
e as nove páginas a 940 × 490 lógicos, sem rolagem horizontal da página.
As tabelas mantêm rolagem interna. Ruff e formatação passaram. A suíte local
teve 172 testes aprovados e 7 dispensados por ausência de um segundo volume
NTFS de teste configurado. A confirmação visual do operador segue pendente.

Por solicitação do operador, as alterações ficam locais para novos ajustes,
sem commit, push, instalação nem publicação. O manual do pacote anterior
continua referente à 0.1.0. Não houve homologação EXE-05 no espelho do Drive
ou DIST-01 em máquina limpa nesta revisão. Manter os testes em árvores fictícias.

## Ícone na barra de tarefas · 0.2.0.dev9 · 20 de dezembro de 2026

O Windows agrupava a janela com o IDLE, embora os ícones da própria janela
já fossem os da pasta azul. O ponto de entrada agora define o identificador
`MyUbbe.ReorganizatorPro.Desktop` antes de criar a aplicação e aplica o logo
ao Qt. O futuro executável gráfico usa o mesmo desenho em ICO com nove
resoluções, de 16 a 256 px. Os atalhos do Inno Setup usam o mesmo identificador.

O iniciador manteve o catálogo local da dev8. Após reabrir a janela, foram
confirmados o título da dev9, o identificador próprio e a pasta azul na
barra de tarefas do Windows. Na execução pelo pythonw, o nome acessível
do botão ainda indica Python. Três testes de navegação e as verificações do
Ruff passaram. Sem empacotamento, instalação, commit, push ou publicação.

## Integração da interface · 21 de dezembro de 2026 · 0.2.0.dev9

O operador aprovou a interface e o ícone e solicitou publicação com testes
exclusivamente locais. A versão inclui a janela, os temas e o ícone aprovados.
Manual, arquivos do instalador e conferência do título acompanham a versão.
O roteiro de verificação só pode desinstalar uma instalação que ele criou.

Pytest local aprovou 172 testes e pulou 7 que exigem um segundo volume NTFS.
Ruff aprovou lint e formatação. A primeira compilação encontrou DLLs alheias
no PATH do terminal. A compilação com o PATH reduzido passou na conferência
de componentes e licenças. O roteiro limita essa mudança ao PyInstaller e
restaura o ambiente em seguida. O repositório não tinha fluxos do GitHub Actions.

A integração do código na main é independente da distribuição do instalador.
O pacote de desenvolvimento é para validação local com dados fictícios.
Antes do lançamento ainda faltam EXE-05 conduzido pelo operador no espelho
autorizado do Drive, DIST-01 em máquina limpa e revisão das atribuições do Qt.

O instalador x64 foi gerado a partir de `66a42ef` com árvore limpa.
SHA-256 `234a797ff03b1ec0fd8b4d6fd34fa985961e8c5f590330407423e934ca169deb`.
Foram aprovadas 15 verificações locais do pacote no Windows 11, incluindo
integridade, licenças, varredura, classificação, revisão, simulação, aprovação
com prévia, exportação XLSX, origem fictícia intacta e abertura e fechamento
da interface. Para preservar a instalação existente, o teste usou os binários
da compilação sem instalar nem desinstalar. O PyInstaller avisou sobre a
importação opcional de tzdata, ausente no ambiente. Não houve falha no fluxo
testado. Integração pelo [PR 20](https://github.com/gleidsoncunha-dev/reorganizator-pro/pull/20).
