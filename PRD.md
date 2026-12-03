# Reorganizator Pro — requisitos do produto

**Nome de trabalho · MASDRA Contabilidade & Gestão Empresarial Ltda.**

## Objetivo

O acervo possui 32.580 entradas de diretório no mapa, com profundidade de até 14 níveis. O aplicativo de desktop deve permitir que a equipe identifique o documento, sua entidade e seu contexto, encontre destinos consistentes e revise a reorganização antes de qualquer intervenção.

A necessidade atual do operador é organizar documentos que estão em qualquer pasta do computador, inclusive pastas sincronizadas pelo Google Drive para computador em modo espelhamento. O aplicativo precisa ler e comparar, e também executar a reorganização aprovada: criar pastas, mover e renomear arquivos e pastas, excluir o que for o caso e conferir se tudo foi transferido.

## Usuários e fluxo

- **Administrador** autoriza raízes, mantém o cadastro e as exclusões, versiona regras de classificação e revisa casos sensíveis.
- **Analista** inventaria, filtra, revisa justificativas, corrige propostas e aprova ou rejeita classificações individualmente ou em lote.
- **Responsável pela homologação** reproduz os cenários em acervo fictício e verifica o histórico, os erros e os limites operacionais. A função poderá ser acumulada pelo administrador. Na edição local inicial, perfis da aplicação organizam o fluxo. A separação entre pessoas depende das contas e permissões reais do Windows antes do uso compartilhado.

O fluxo começa pela seleção de uma raiz autorizada ou pela importação local de um mapa de pastas. O analista acompanha o progresso, consulta a árvore existente e a proposta, resolve ambiguidades, simula e exporta a revisão. Aprovar na aplicação cria um registro no banco local. Na `0.2.0`, o analista executa o plano aprovado em lotes, acompanha o resultado, confere a transferência e, se preciso, reverte.

## Primeira versão operacional · somente leitura (`0.1.0`)

- Inventário incremental somente leitura com consulta, pausa, cancelamento e retomada.
- Dashboard, árvores original e proposta, comparação lado a lado, filtros e centrais de classificação e propostas.
- Classificação explicável de PJ, MEI, PF, rural e doméstico, com aliases, categorias editáveis e confiança baseada em regras.
- Simulação com operações hipotéticas, destino, motivo, volume, dependências, conflitos e riscos.
- Indícios de pastas vazias, nomes semelhantes, resíduos, versões de documentos e duplicidade exata quando houver hash autorizado.
- Exportação local em CSV, JSON e XLSX protegida pelo mesmo modelo de acesso do inventário.

## Segunda versão operacional · execução

A versão `0.2.0` executa o plano aprovado em pastas reais escolhidas pelo operador. As regras estão na [seção 8 da SPEC](SPEC.md#8-segurança-e-execução).

- Origens em qualquer pasta NTFS local do computador, inclusive o Meu Drive em modo espelhamento do Google Drive para computador. O modo streaming do Drive, pastas de rede e unidades removíveis continuam só para leitura.
- Execução em lotes com prévia e código de confirmação, pausa, cancelamento, retomada e recuperação após interrupção.
- Criação das pastas do destino, movimento e renomeação de arquivos, movimento de pastas inteiras e transferência entre volumes com conferência por SHA-256.
- Exclusão sempre para a Lixeira do Windows, nunca definitiva, com motivo registrado: cópia exata confirmada, resíduo configurado, origem já transferida, pasta que ficou vazia ou decisão do operador. Regras sugerem; só o operador aprova exclusões.
- Reversão individual ou em lote, inclusive restauração do que foi para a Lixeira.
- Conferência de transferência por plano ou entre duas pastas quaisquer, que aponta o que faltou, o que chegou diferente e o que ficou para trás.
- No espelho do Drive, aviso de que as mudanças chegam à nuvem, bloqueio de movimentos entre contas e de itens nativos até a homologação, e registro separado da conferência de sincronização.

A liberação para pastas reais depende dos critérios EXE-01 a EXE-07 aprovados em árvores fictícias e numa pasta de teste autorizada do espelho. A primeira execução em cada pasta pede ao operador que confirme como recuperará os arquivos se algo der errado. O Google Drive propaga as alterações locais para a nuvem e para outros dispositivos. [Google Drive — streaming e espelhamento](https://support.google.com/drive/answer/13401938)

## Condições de aceite do produto

1. A fotografia da origem permanece idêntica antes e depois de cada fluxo somente leitura: inventário, classificação, simulação e conferência.
2. O analista consegue rastrear a origem, a regra e a versão de uma proposta, corrigir a classificação e entender conflitos.
3. A identidade do cliente e o contexto documental se mantêm preservados. Ambiguidades chegam à revisão em vez de produzir associações automáticas.
4. Diretórios restritos, arquivos em nuvem, atalhos e formatos nativos aparecem apenas conforme a política de exclusão e com o estado apropriado.
5. A interface continua respondendo com uma massa fictícia compatível com o crescimento previsto. Os testes e metas de homologação estão na [SPEC.md](SPEC.md).
6. Depois de executar, a árvore final corresponde ao plano aprovado, a conferência de transferência não acusa item perdido, e todo arquivo excluído está na Lixeira com motivo registrado e pode ser restaurado pelo aplicativo enquanto a Lixeira o mantiver.
