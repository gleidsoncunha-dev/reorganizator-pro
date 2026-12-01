# Reorganizator Pro — requisitos do produto

**Nome de trabalho · MASDRA Contabilidade & Gestão Empresarial Ltda.**

## Objetivo

O acervo possui 32.580 entradas de diretório no mapa, com profundidade de até 14 níveis. O aplicativo de desktop deve permitir que a equipe identifique o documento, sua entidade e seu contexto, encontre destinos consistentes e revise a reorganização antes de qualquer intervenção.

## Usuários e fluxo

- **Administrador** autoriza raízes, mantém o cadastro e as exclusões, versiona regras de classificação e revisa casos sensíveis.
- **Analista** inventaria, filtra, revisa justificativas, corrige propostas e aprova ou rejeita classificações individualmente ou em lote.
- **Responsável pela homologação** reproduz os cenários em acervo fictício e verifica o histórico, os erros e os limites operacionais. A função poderá ser acumulada pelo administrador. Na edição local inicial, perfis da aplicação organizam o fluxo. A separação entre pessoas depende das contas e permissões reais do Windows antes do uso compartilhado.

O fluxo começa pela seleção de uma raiz autorizada ou pela importação local de um mapa de pastas. O analista acompanha o progresso, consulta a árvore existente e a proposta, resolve ambiguidades, simula e exporta a revisão. Aprovar na aplicação cria um registro no banco local.

## Primeira versão operacional

- Inventário incremental somente leitura com consulta, pausa, cancelamento e retomada.
- Dashboard, árvores original e proposta, comparação lado a lado, filtros e centrais de classificação e propostas.
- Classificação explicável de PJ, MEI, PF, rural e doméstico, com aliases, categorias editáveis e confiança baseada em regras.
- Simulação com operações hipotéticas, destino, motivo, volume, dependências, conflitos e riscos.
- Indícios de pastas vazias, nomes semelhantes, resíduos, versões de documentos e duplicidade exata quando houver hash autorizado.
- Exportação local em CSV, JSON e XLSX protegida pelo mesmo modelo de acesso do inventário.

## Evolução condicionada

Uma versão posterior poderá movimentar e reverter arquivos binários regulares com aprovação, journal persistente e recuperação. Essa evolução depende de homologação fictícia, verificação de comportamento em ambiente Google Drive autorizado e liberação expressa do administrador. O Google Drive pode propagar alterações locais a outros dispositivos. [Google Drive — streaming e espelhamento](https://support.google.com/drive/answer/13401938)

## Condições de aceite do produto

1. A fotografia da origem permanece idêntica antes e depois de cada fluxo da primeira versão.
2. O analista consegue rastrear a origem, a regra e a versão de uma proposta, corrigir a classificação e entender conflitos.
3. A identidade do cliente e o contexto documental se mantêm preservados. Ambiguidades chegam à revisão em vez de produzir associações automáticas.
4. Diretórios restritos, arquivos em nuvem, atalhos e formatos nativos aparecem apenas conforme a política de exclusão e com o estado apropriado.
5. A interface continua respondendo com uma massa fictícia compatível com o crescimento previsto. Os testes e metas de homologação estão na [SPEC.md](SPEC.md).
