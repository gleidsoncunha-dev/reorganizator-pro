# Reorganizator Pro — especificação técnica

**Versão documental 0.1 · 1 de dezembro de 2026 · proposta para homologação**

Requisitos em [PRD.md](PRD.md), evidência em [DIAGNOSTICO.md](DIAGNOSTICO.md) e taxonomia inicial em [PLANO_CLASSIFICACAO.md](PLANO_CLASSIFICACAO.md).

## 1. Plataforma e decisões

| Camada |Escolha | Motivo |
|---|---|---|
| Plataforma | Aplicativo local para Windows x64 com Python 3.14 em ambiente virtual | O Drive é montado no Windows e o Python 3.14 x64 já está disponível nesta estação. Fixar versões compatíveis no primeiro pacote validado. [Qt for Python no PyPI](https://pypi.org/project/PySide6/) |
| Interface | PySide6 com Qt Widgets, `QTreeView`, `QTableView` e modelos que buscam dados em páginas | Suporta árvores, tabelas e processamento de grandes listas no padrão nativo do Windows. [QAbstractItemModel](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QAbstractItemModel.html) |
| Inventário | `os.scandir`, `pathlib`, adaptador Windows e importador de mapa | Usa metadados para a leitura inicial e concentra regras do volume e do provedor. [Python — interfaces do sistema operacional](https://docs.python.org/3.14/library/os.html) |
| Persistência | SQLite local via `sqlite3`, SQL parametrizado e migrações numeradas | Um escritor em lotes e leitores independentes atendem ao fluxo inicial. Usar WAL somente em volume local e com SQLite corrigido. SQLAlchemy pode ser reconsiderado se surgirem múltiplos backends ou manutenção relevante do mapeamento. [SQLite — WAL](https://www.sqlite.org/wal.html) |
| Configuração | YAML com PyYAML em modo seguro e modelos Pydantic para validação | Regras editáveis, campos verificáveis, versões e mensagens compreensíveis. |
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
    planning/        Duplicidades, conflitos, simulação e revisão
    persistence/     SQLite, migrações e consultas
    windows/         Raízes, atributos, caminhos e políticas de acesso
    reports/         CSV, JSON, XLSX e redação de dados
    ui/              Dashboard, árvores, revisão, operações e configurações
  config/            classification.yaml, aliases.yaml, naming_rules.yaml, exclusions.yaml
  tests/             Dados gerados e testes unitários e de integração
  scripts/           Homologação, diagnóstico e empacotamento
```

Serviços de inventário, classificação e planejamento usam interfaces independentes de Qt. O modelo da interface lê dados paginados. Operações que consultam disco ou banco em volume rodam em trabalhador de segundo plano, com sinais de progresso e atualização visual agregada. As conexões SQLite pertencem a suas threads. A camada de gravação serializa mudanças. Uma instância de trabalho por base impede varreduras simultâneas sobre o mesmo inventário. A execução de movimentações é uma fase posterior à v0.1.

Nesta estação, o Python 3.14.4 reportou SQLite 3.50.4. A implementação deve usar o journal padrão nesse ambiente ou validar um runtime com a correção disponível em 3.51.3 ou posterior ou em backport oficial antes de ativar WAL. O pacote Windows deve repetir essa verificação. [SQLite — correção do WAL](https://www.sqlite.org/wal.html#the_wal_reset_bug)

## 3. Origens e inventário

**Mapa textual.** Importar o formato ASCII de árvore do Windows, com Windows-1252 para o arquivo diagnosticado e detecção explícita de UTF-8/BOM para outros mapas. Validar cabeçalho, profundidade, pai e entradas não reconhecidas. Preservar a raiz declarada como proveniência textual e solicitar mapeamento explícito para uma raiz Windows quando aplicável. O importador abre somente o TXT. Aplicar exclusões enquanto lê, antes de persistir os ramos. Para itens e descendentes excluídos, guardar apenas contagens e motivo genérico. Diretórios admitidos e vistos apenas no mapa recebem o estado `somente_mapa`. Volume, datas, hash, estado de disponibilidade e confirmação de diretório vazio ficam indefinidos.

**Varredura.** O usuário escolhe e confirma uma raiz autorizada. Enumerar por lotes e guardar fila de diretórios, raiz, instante de observação e versão das exclusões. Usar lotes iniciais de até 1.000 registros e atualizar a interface até quatro vezes por segundo. O ponto de retomada ocorre ao concluir uma unidade de trabalho ou na última transação confirmada. Uma pasta que ficou em progresso retorna à fila. A inserção idempotente evita duplicatas na retomada.

**Incremental.** Quando não houver prova confiável de que um ramo está idêntico, enumerar seus filhos novamente. Reutilizar classificação e hash somente enquanto observação, política e impressão digital aplicáveis coincidirem. Uma pasta com erro de enumeração ou um volume desconectado coloca seu ramo em estado desconhecido. Marcar ausências apenas após concluir com sucesso a enumeração do pai correspondente na mesma rodada. Só afirmar que uma pasta está vazia se a enumeração completa do diretório confirmar zero filhos e nenhum acesso for incerto.

**Metadados.** Guardar caminho relativo e raiz, nome, tipo, extensão, tamanho opcional, criação quando disponível, modificação com precisão disponível, profundidade, atributos do Windows, estado de disponibilidade e código de erro sanitizado. Usar datas UTC no banco e fuso local na interface. Não usar datas do sistema de arquivos como competência fiscal.

**Itens especiais.** Diferenciar arquivo, diretório, referência nativa do Google Workspace, atalho, link simbólico, junção, ponto de nova análise, restrito, indisponível e desconhecido. O adaptador manifesta o estado dos indicadores de metadados e trata informações incompletas como desconhecidas. O comportamento de atributos no Google Drive virtual precisa ser homologado. Links, junções e pontos de nova análise de diretório ficam sem travessia por padrão. A montagem da raiz é confirmada explicitamente. Qualquer exceção futura para um tipo de ponto de nova análise requer validação do provedor e da contenção da raiz. Representações como `.gdoc`, `.gsheet`, `.gslides`, `.gshortcut`, `.lnk` e `.url` usam o tratamento especial. [Google Drive — streaming e espelhamento](https://support.google.com/drive/answer/13401938) · [Microsoft — atributos de arquivo](https://learn.microsoft.com/en-us/windows/win32/fileio/file-attribute-constants) · [Microsoft — pontos de nova análise](https://learn.microsoft.com/en-us/windows/win32/fileio/reparse-points)

## 4. Persistência

| Tabela prevista | Dados e invariantes |
|---|---|
| `roots` | ID, caminho autorizado, tipo de origem, identidade do volume quando verificável, políticas e estado. |
| `scan_runs`, `scan_queue` | Sessão, início/fim, escopo, versão das exclusões, progresso, fila e diagnósticos agregados. |
| `items` | ID, raiz, pai, nome original, chave Windows conservadora, tipo, metadados, disponibilidade, primeira e última observação, status de verificação. |
| `file_hashes` | ID do item, algoritmo, hash, instante e impressão digital associada. Invalidar ao detectar mudança ou dúvida sobre identidade. |
| `clients`, `client_bindings` | Entidade interna estável, código em texto, tipo, status, rótulo oficial, vínculo explícito com raízes/prefixos históricos e proveniência da conferência. Matrículas são vinculadas ao empregador. |
| `rule_revisions`, `categories` | Versão imutável do conjunto de regras aplicado, identificadores estáveis, taxonomia, alias, confiança e checksum. |
| `suggestions` | Item, revisão, categoria, cliente opcional, departamento, exercício, competência, marcadores, evidências, confiança, motivo, destino e estado. |
| `plans`, `operations`, `conflicts` | Plano, escopo, impressão digital das sugestões, operações hipotéticas, origem, destino, bytes apurados, bloqueios e dependências. |
| `reviews` | Registro de aprovação, rejeição ou ajuste, operador, instante, revisão aceita, destino aceito e escopo. Alterações geram um registro adicional. |
| `journal` | Fase posterior. UUID, operação, aprovação, estágio, origem, destino, tempos, resultados, hashes e códigos de erro. |

Usar chave estrangeira e índices por raiz/pai/nome, tipo/status, cliente, departamento, exercício/competência, confiança, fingerprint, tamanho/hash e destino. Paginar com cursor estável composto por ordenação e ID. Paginação continua válida dentro da mesma revisão de inventário. Para volumes de centenas de milhares de itens, medir consultas indexadas antes de acrescentar busca textual especializada.

Gravar a base e seus arquivos auxiliares fora do Drive e do repositório, em área local sob a conta autorizada. Usar permissões do Windows para base, journal, logs e exportações. Falha na verificação das permissões impede criar ou abrir o catálogo em local inseguro. A proteção em repouso deve considerar a configuração do Windows e do volume. SQLite padrão armazena os dados sem criptografia própria. Backups do catálogo devem usar a API de backup com destino protegido e ser testados por restauração. [SQLite — backup](https://www.sqlite.org/backup.html)

## 5. Classificação, nomenclatura e duplicidades

1. Aplicar exclusões. Identificar raiz, contexto da entidade e tipo. Código explícito preserva zeros. Somente uma ligação inequívoca no cadastro pode atribuir uma entidade. Um prefixo em um departamento ou numa pasta de funcionário usa o contexto local. Divergência entre vínculos, nomes ou papéis deixa pendência. O primeiro incremento usa cadastro local de teste preenchido com dados fictícios. A fonte oficial do piloto, como cadastro mantido pelo administrador ou arquivo exportado de sistema existente, será definida antes de importar dados de clientes.
2. Normalizar apenas a busca por acentuação, pontuação, separador, caixa e aliases versionados. Considerar nome do arquivo, pasta imediata, ancestrais, extensão e metadados disponíveis. Regras que competem apresentam justificativas. A similaridade ortográfica pode sugerir termo documental para revisão. Identidades, códigos e competências exigem evidência própria.
3. Extrair mês dentro de 01 a 12 e validar datas de calendário. Priorizar pistas explícitas e revisar discrepâncias entre o nome do arquivo e o caminho. Um ano isolado pode significar um documento anual. A forma `13-AAAA` requer evidência explícita de décimo terceiro e nunca gera um mês 13. A parcela é um campo separado. Conteúdo de documentos e OCR dependem de autorização e de uma etapa posterior com processamento local.
4. Gerar destino com regra e justificativa. Os padrões permitidos são `AAAA-MM - DOCUMENTO.ext`, `AAAA-MM-DD - DOCUMENTO.ext` e `AAAA - DOCUMENTO.ext`. Preservar extensão e marcadores originais, como `PAGO`, `SEM MOVIMENTO`, `RECALCULADO` e `RETIFICADO`. Um descritor incerto permanece no nome original até revisão. A correspondência textual de lookup não altera a identidade física do item.
5. Pontuar evidências com regras e pesos versionados. Limites iniciais de 95–100 para alta, 80–94 para conferência e abaixo de 80 para manual. A interface exibe pontuação de regra e justificativas. Nenhum limite habilita movimentação. Alteração da regra, da origem ou do destino invalida a aprovação anterior.

Separar **duplicidade exata** de semelhança de nomes, nomes iguais com conteúdo divergente, famílias de versões e possíveis pastas duplicadas. Para confirmar conteúdo idêntico, agrupar por tamanho conhecido e exigir o mesmo SHA-256 confirmado para ambas as observações. Hash só em solicitação explícita, em arquivos regulares com disponibilidade local verificada, com orçamento limitado. Se a leitura falhar ou metadados indicarem alteração antes ou depois, descartar o resultado. Arquivos de localidade desconhecida, nativos, atalhos, excluídos ou apenas na nuvem ficam fora do hash. Buscar nomes similares em grupos limitados por contexto para evitar comparação de todos com todos. Identificar resíduos por padrões configuráveis e manter resultados segmentados por cliente. Nunca consolidar, excluir ou substituir item.

## 6. Simulação e revisão

Para cada ação prevista, mostrar identificador, origem, destino exato proposto, tipo, motivo, evidências, revisão da regra, confiança, tamanho conhecido, riscos, bloqueios e dependências. A prévia agrega contagem, volume conhecido e itens com tamanho indefinido. Criações de diretório são dependências virtuais da operação. A política inicial trata movimentos encadeados, ciclos e mudanças apenas de caixa como conflitos para revisão. Nenhum diretório de destino é criado na simulação.

Detectar destino existente, destinos planejados sobrepostos, ancestral que é arquivo, origem e destino equivalentes, colisão em semântica Windows, travessia fora da raiz, caminhos de dispositivo e UNC não autorizados, fluxos alternativos do NTFS, nomes reservados, componentes inválidos, segmentos longos, pontos de nova análise no caminho, origem alterada, acesso desconhecido e origem/destino em política de exclusão. Comparações normalizadas são um alerta complementar. A verificação do caminho real prevalece e deve ser repetida na futura execução. Medir caminho completo em UTF-16 e o tamanho de cada segmento, com orçamento dependente do provedor e política inicial conservadora. [Microsoft — limites de caminhos](https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation)

Ações de revisão incluem aceitar, rejeitar, ajustar destino dentro de raízes permitidas, acrescentar categoria e propor revisão de regra. Antes de aprovar seleção em lote, mostrar contagem, valores agregados e operações impedidas. A aprovação é da revisão atual do plano. Aprovar não altera arquivos. Alteração da origem, do destino, das regras, da aprovação ou perda de evidência relevante torna a operação pendente de revalidação.

## 7. Interface e relatórios

- **Dashboard.** Totais de arquivos, pastas, bytes conhecidos, profundidade, classificados, pendentes, duplicidades confirmadas/possíveis, conflitos e aprovados. Exibir modo mapa e campos indisponíveis quando aplicável.
- **Explorador e comparador.** Árvore atual e proposta lado a lado, expansão sob demanda, busca por arquivos ou pastas e filtros por cliente, departamento, exercício e competência.
- **Central de classificação.** Justificativas, confiança, origem, destino, filtros, rejeição, aprovação individual e em lote, edição de destinos e categorias.
- **Central de operações.** Fila simulada com estados e histórico. Executadas, falhas e revertidas ficam disponíveis na evolução de migração.
- **Configurações.** Raízes, regras, nomenclatura, categorias, exclusões, confiança e limites. Validar o YAML e mostrar alterações antes de ativar novas regras.
- **Relatórios.** Paginar resultados e escrever CSV, JSON e XLSX sem carregar toda a seleção. Marcar campos desconhecidos e a natureza da fonte. Neutralizar fórmulas em campos de texto no CSV/XLSX, inclusive nomes iniciados por `=`, `+`, `-` ou `@`. Usar destino local escolhido e protegido. Suprimir credenciais, conteúdo e nomes de itens protegidos das exportações e logs operacionais.
- **Visual.** Branco, cinza e preto, com foco visível, navegação por teclado e contraste para estados. O layout deve manter uso em escalas altas do Windows sem truncar informações decisivas.

## 8. Segurança e evolução de movimentação

Exclusões padrão abrangem chaves, certificados `.pfx`, `.p12`, `.pem` e `.key`, cofres de senhas, tokens, credenciais, backups e diretórios sensíveis configurados. Evitar enumerar descendentes de área excluída. Registrar contagens e razão genérica quando possível. Nunca persistir segredos, conteúdo ou nome de item excluído em diagnóstico comum. O administrador valida as exclusões antes do piloto e é responsável por autorizar revisões específicas da política. Caminhos e destinos autorizados são conferidos por componente, sem aceitar saltos por reparse point. A primeira versão não requer credenciais de Google Drive, APIs externas, acesso remoto ou permissões de administrador.

A futura migração exige um build homologado e liberação expressa. Atender apenas arquivos regulares de um mesmo volume e conjunto de raízes homologadas. Antes de cada ação, revalidar identidade e metadados da origem, ausência de destino, política de acesso e fingerprint aprovado. Usar operação Windows de renomeação sem substituição, com semântica comprovada no volume alvo. A falha por destino surgido durante a operação deve preservar os dois itens. Bloquear arquivos abertos ou indisponíveis conforme o erro retornado. Não usar cópia seguida de exclusão como fallback.

O journal registra intenção durável antes da ação e confirmação após revalidar a integridade. Depois de uma interrupção, origem existente com destino ausente e identidade confirmada pode voltar à fila após nova aprovação quando necessária. Origem ausente com destino existente e identidade comprovada pode receber confirmação recuperada. Os demais casos exigem intervenção manual. Reversão individual ou em lote usa as mesmas verificações, preserva destino ocupado e registra a ação inversa. Registrar a confirmação pelo sistema de arquivos e a situação da sincronização como evidências distintas. Backup independente continua requisito de operação com dados reais.

## 9. Homologação e critérios verificáveis

Todos os testes serão executados com árvore gerada para homologação. As metas abaixo são propostas iniciais e devem ser medidas no Windows x64 de referência, registrando versão, armazenamento, RAM e tamanho do conjunto. Cada fase publica seu resultado no handoff.

| ID | Critério | Verificação |
|---|---|---|
| INV-01 | Mapa importa hierarquia sem abrir a raiz referenciada e informa erros de recuo ou codificação. | Mapas fictícios com CP1252, UTF-8 e linhas inválidas. Monitorar acessos ao disco. |
| INV-02 | Fluxos de inventário e simulação preservam nomes, caminhos, conteúdo, tamanho, data de modificação e atributos dos arquivos de origem. | Fotografias da árvore antes e depois. Interceptar primitivas de escrita na origem. |
| INV-03 | Retomada após interrupção não duplica registros e acesso negado não produz exclusão indevida ou falso vazio. | Cancelamento, falhas de acesso, desconexão fictícia e retomada. |
| SEG-01 | Caminhos restritos, links, junções, reparse points, placeholders ambíguos e arquivos nativos não escapam à política. Nenhum nome excluído chega ao banco pelo importador. | Estruturas fictícias Windows, importação de mapa com ramos protegidos e adaptador simulado que detecta tentativas de abrir conteúdo ou acessar fora da raiz. |
| CLS-01 | Código com zeros persiste e múltiplas entidades possíveis seguem para revisão. Aliases documentais não alteram vínculo. | Casos fictícios com prefixos repetidos, códigos parecidos e matrículas. |
| CLS-02 | A regra extrai datas válidas, mantém marcadores e isola `13-AAAA` sem contexto. | Tabela de casos com retificação, recálculo, meses, parcelas e discrepâncias. |
| DUP-01 | Exata somente com hash de ambos. Nenhuma leitura de conteúdo na varredura padrão. | Arquivos homônimos diferentes, iguais entre clientes e placeholders fictícios. |
| SIM-01 | Plano lista origem, destino, volume, conflitos e dependências. Bloqueia colisões inclusive em lotes e invalida aprovação desatualizada. | Origem modificada, destino existente, diferenças de caixa, dispositivo reservado, caracteres e caminho longo. |
| UI-01 | Árvores e tabelas paginadas continuam consultáveis durante a varredura. | Massa fictícia de 300 mil itens. Metas iniciais de página indexada em até 500 ms no p95 e resposta à solicitação de pausa em até 1 s após retorno da chamada atual do provedor. |
| EXP-01 | CSV, JSON e XLSX preservam os campos conhecidos, protegem nomes restritos e neutralizam fórmulas. | Conferência de saída com conteúdo de teste e entradas potencialmente perigosas. |
| MIG-01 | Fase posterior. Corridas, interrupção e conflito de reversão preservam a integridade sem sobrescrita. | Injeção de falha antes/depois da operação, destino criado concorrentemente e recuperação em volumes fictícios autorizados. |
| DIST-01 | Distribuição só é marcada pronta após execução do pacote em máquina limpa. | Smoke do instalador, abertura, scan fictício, revisão, exportação e verificação de licenças. |
