# Reorganizator Pro — etapas e homologação

**Handoff inicial · 1 de dezembro de 2026**

| Fase | Entrega | Critério para concluir | Estado |
|---|---|---|---|
| 0 Diagnóstico | Leitura integral do mapa, métricas, padrões, riscos e taxonomia preliminar. | Integridade estrutural, contagens reconciliadas e decisões ligadas às evidências. | Concluída com mapa textual. |
| 1 Especificação | PRD, SPEC, plano documental, roadmap e instruções do projeto. | Documentos coerentes, critérios de aceite vinculados e decisões de arquitetura registradas. | Documentação inicial para homologação. |
| 2 Inventário | Importador TXT, adaptador Windows, SQLite, fila retomável e relatório local inicial. | INV-01 a INV-03 e SEG-01 em estrutura fictícia. | Pendente. |
| 3 Classificação | Cadastro e vínculos, taxonomia YAML, aliases, competências, nomenclatura e triagem de duplicidades. | CLS-01, CLS-02 e DUP-01 com casos fictícios representativos. | Pendente. |
| 4 Simulação | Plano persistente, riscos, dependências, aprovação e exportação. | SIM-01 e EXP-01. Simulação sem alterações na origem e no destino. | Pendente. |
| 5 Interface | Dashboard, árvores, comparador, revisão, operações e configurações com PySide6. | UI-01 e fluxo completo até exportação. | Pendente. |
| 6 Migração | Aprovações, execução controlada, journal, recuperação e reversão. | MIG-01 em massa fictícia e componentes de escrita homologados. | Liberação condicionada à homologação e à autorização expressa. |
| 7 Testes e homologação | Regressão, segurança, desempenho, usabilidade e comportamento do provedor em ambiente autorizado. | Evidência de cada critério aplicável e registro de limitações. | Pendente. |
| 8 Distribuição | Executável Windows x64, instalação e manual. | DIST-01 em máquina limpa e checagem de componentes e licenças. | Pendente. |

A primeira entrega operacional reúne as fases 2 a 5, passa pelos testes aplicáveis da fase 7 e pode ser empacotada separadamente em modo somente leitura. O marco proposto é `0.1.0`. A numeração será aplicada ao código e ao artefato quando houver aplicação. O fluxo de migração não integra esse marco.

Para o primeiro incremento, criar uma árvore fictícia com hierarquia de 14 níveis, aliases, nomes ambíguos, itens em diferentes estados e colisões. Implementar o importador e a persistência antes da enumeração do volume. Depois, conectar o scanner somente leitura e medir retomada. A documentação está na [SPEC.md](SPEC.md).

Até esta entrega foram verificados o mapa e a base documental. Ainda faltam testes de software, medições de desempenho, verificação de atributos no volume virtual e homologação dos fluxos de execução. Antes do piloto real, confirmar com o administrador a fonte oficial do cadastro de clientes, os vínculos ambíguos, a área oficial para documentos transversais, a política de exclusões e os nomes finais de categorias. Os casos duvidosos seguem para revisão. O primeiro incremento pode usar cadastro fictício e exclusões padrão.

Para a publicação inicial no GitHub, foram conferidos os links relativos entre os seis documentos Markdown e revisado o conteúdo para manter fora do repositório o mapa real, dados de clientes e credenciais. A especificação segue na versão documental 0.1.
