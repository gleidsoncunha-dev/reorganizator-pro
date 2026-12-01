# Reorganizator Pro — etapas e homologação

**Handoff inicial · 1 de dezembro de 2026**

| Fase | Entrega | Critério para concluir | Estado |
|---|---|---|---|
| 0 Diagnóstico | Leitura integral do mapa, métricas, padrões, riscos e taxonomia preliminar. | Integridade estrutural, contagens reconciliadas e decisões ligadas às evidências. | Concluída com mapa textual. |
| 1 Especificação | PRD, SPEC, plano documental, roadmap e instruções do projeto. | Documentos coerentes, critérios de aceite vinculados e decisões de arquitetura registradas. | Documentação inicial para homologação. |
| 2 Inventário | Importador TXT, adaptador Windows, SQLite, fila retomável e relatório local inicial. | INV-01 a INV-03 e SEG-01 em estrutura fictícia. | Base e relatório em `0.1.0.dev4`. Reconciliação e homologação do provedor pendentes. |
| 3 Classificação | Cadastro e vínculos, taxonomia YAML, aliases, competências, nomenclatura e triagem de duplicidades. | CLS-01, CLS-02 e DUP-01 com casos fictícios representativos. | Implementada e validada localmente em `0.1.0.dev5`. |
| 4 Simulação | Plano persistente, riscos, dependências, aprovação e exportação. | SIM-01 e EXP-01. Simulação sem alterações na origem e no destino. | Pendente. |
| 5 Interface | Dashboard, árvores, comparador, revisão, operações e configurações com PySide6. | UI-01 e fluxo completo até exportação. | Pendente. |
| 6 Migração | Aprovações, execução controlada, journal, recuperação e reversão. | MIG-01 em massa fictícia e componentes de escrita homologados. | Liberação condicionada à homologação e à autorização expressa. |
| 7 Testes e homologação | Regressão, segurança, desempenho, usabilidade e comportamento do provedor em ambiente autorizado. | Evidência de cada critério aplicável e registro de limitações. | Pendente. |
| 8 Distribuição | Executável Windows x64, instalação e manual. | DIST-01 em máquina limpa e checagem de componentes e licenças. | Pendente. |

A primeira entrega operacional reúne as fases 2 a 5, passa pelos testes aplicáveis da fase 7 e pode ser empacotada separadamente em modo somente leitura. O marco proposto é `0.1.0`. A numeração será aplicada ao código e ao artefato quando houver aplicação. O fluxo de migração não integra esse marco.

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
