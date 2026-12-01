# Reorganizator Pro — plano de classificação documental preliminar

Os identificadores são estáveis por categoria e podem ter rótulos editáveis e aliases. A árvore proposta é calculada sob demanda. Uma pasta só aparece na proposta quando há item destinado a ela ou quando o administrador a adiciona ao plano. Os nomes existentes e vínculos originais permanecem disponíveis para auditoria. As regras abaixo se apoiam nas medições do [diagnóstico](DIAGNOSTICO.md).

## Estrutura principal

| Código | Categoria | Aplicação inicial |
|---|---|---|
| 00 | ENTRADA E TRIAGEM | Pendências e revisão. Na primeira versão, a fila é virtual no aplicativo. |
| 01 | CLIENTES | Documentos com vínculo de entidade confirmado. |
| 02 | GESTÃO DO ESCRITÓRIO | Administração, financeiro interno, processos e qualidade. |
| 03 | BASE DE CONHECIMENTO | Legislação, manuais, cursos, referências e procedimentos. |
| 04 | MODELOS E FORMULÁRIOS | Modelos em branco, checklists, formulários e minutas padrão. |
| 05 | TECNOLOGIA E SISTEMAS | Manuais de sistemas, instalações e integrações operacionais. |
| 06 | ACESSOS RESTRITOS | Área reservada para governança. Exclusões de segurança têm precedência e os itens protegidos ficam sem sugestão de movimentação. |
| 90 | ACERVO HISTÓRICO | Legado geral e coleções de encerramento institucional. Histórico de cliente identificado permanece no cliente. |
| 99 | BACKUPS | Coleções identificadas como cópias de segurança. Inventário de conteúdo fica excluído por padrão. |

Dentro de `01 - CLIENTES`, manter `01 - PESSOAS JURÍDICAS` com ativos e inativos, `02 - PESSOAS FÍSICAS` com clientes PF e imposto de renda, `03 - PRODUTORES RURAIS` com ativos, inativos e ITR, `04 - EMPREGADORES DOMÉSTICOS` com ativos e inativos, e `05 - CLIENTES AVULSOS`. MEI é um perfil de aplicação do modelo de PJ. O status é concedido pelo cadastro ou revisado pelo administrador. A presença em um ramo antigo é evidência para sugerir revisão de status.

| Perfil | Núcleo de categorias |
|---|---|
| PJ | Cadastro e societário, fiscal, contábil, pessoal, financeiro, certidões, certificados, contratos, comunicações, consultoria e histórico. |
| MEI | Cadastro e CCMEI, DAS-MEI, DASN-SIMEI, documentos fiscais, obrigações de empregado se aplicáveis, certidões e histórico. |
| PF | Identificação protegida, declarações, recibos, informes e comprovantes, pendências e retificações por exercício. |
| Rural | Cadastro rural, ITR, documentos fiscais, livro-caixa da atividade quando aplicável, folha, certidões e histórico. |
| Doméstico | Cadastro protegido, eSocial Doméstico, DAE, folha, férias, décimo terceiro, afastamentos e rescisão. |
| Avulso | Serviço, protocolos, comprovantes, período e histórico, com vínculo de entidade explícito. |

## Categorias analíticas por departamento do cliente PJ

| Código | Departamento | Folhas ou ramos iniciais |
|---|---|---|
| 01 | CADASTRO E SOCIETÁRIO | Cartão CNPJ, contrato social e alterações, inscrições estadual e municipal, documentos dos sócios, alvarás e licenças, enquadramento, junta comercial, responsabilidade técnica e cadastros públicos. |
| 02 | DEPARTAMENTO FISCAL | Cadastros e configurações, notas de entrada, saída e serviços, XML, Simples Nacional com PGDAS-D/DAS/DEFIS, ICMS, ICMS ST, ISS, PIS/COFINS, IRPJ/CSLL, EFD ICMS IPI, EFD Contribuições, DCTF, DCTFWeb/MIT, EFD-Reinf, obrigações diversas, parcelamentos, fiscalização e regimes especiais. |
| 03 | DEPARTAMENTO CONTÁBIL | Plano de contas, saldos iniciais, documentos contábeis, extratos, conciliações, imobilizado, balancetes, balanço, DRE, outras demonstrações, diário, razão, ECD, ECF, lucros e encerramento. |
| 04 | DEPARTAMENTO PESSOAL | Convenções, cadastros, funcionários ativos e inativos, folha, recibos, pró-labore, férias, décimo terceiro, eSocial, DCTFWeb, FGTS Digital, obrigações históricas com GFIP e SEFIP, SST, fiscalizações e processos trabalhistas. |
| 05 | FINANCEIRO | Honorários, cobranças, acordos, inadimplência, serviços extraordinários e comprovantes. |
| 06 | CERTIDÕES E REGULARIDADE | Receita Federal, PGFN, SEFAZ, prefeitura, FGTS, CNDT e consultas. |
| 07 | CERTIFICADOS DIGITAIS | e-CNPJ, e-CPF, solicitação, renovação e termos administrativos. Arquivos de chave privada e credenciais são excluídos. |
| 08 | CONTRATOS E PROCURAÇÕES | Contratos, propostas, aditivos, distratos e procurações. |
| 09 | COMUNICAÇÕES E PROTOCOLOS | Protocolos, notificações, autorizações, orientações e atendimentos. |
| 10 | CONSULTORIA E SERVIÇOS AVULSOS | Declarações de faturamento, planejamento, pareceres, simulações e projetos. |
| 99 | HISTÓRICO | Contador anterior, versões substituídas e documentação legada, preservando proveniência. |

Em pessoal, funcionários têm cadastro próprio com matrícula e vínculo ao empregador. A estrutura pode conter documentos pessoais, admissão, contrato, alterações, férias, afastamentos e atestados, advertências, benefícios, ASO e rescisão. Os ramos de SST podem conter PGR, PCMSO, LTCAT, PPP, eventos e CAT. A estrutura do décimo terceiro agrupa o exercício seguido de primeira parcela, segunda parcela e encargos. Cada subdivisão exige evidência específica.

## Desempates e origem oficial

- Aplicar **obrigação → exercício → competência** quando o documento tiver periodicidade mensal. Declarações anuais e demonstrativos de encerramento usam apenas exercício. Se período ou cliente for ambíguo, manter a proposta em revisão.
- Reconhecer `E SOCIAL`, `DCTF WEB`, `DOCS PESSOAIS` e `DPTO PESSOAL` como aliases controlados. DCTF histórica, DCTFWeb, FGTS Digital e GFIP/SEFIP têm categorias distintas.
- Quando houver uso por mais de um departamento, o destino principal segue a origem documental validada. A proposta inicial é **Fiscal** para DCTFWeb consolidada e MIT, e **Pessoal** para evidências de folha, eSocial e apuração previdenciária de pessoal. Um nome isolado `DCTFWEB` exige contexto para determinar a origem. O segundo departamento usa referência no inventário. Atalhos físicos ou no Google Drive dependem de especificação e homologação futuras.
- Conservar a versão e o estado com evidência distinta. Um comprovante associado a uma guia e uma retificação de declaração são itens documentais próprios. Arquivos idênticos de clientes diferentes permanecem vinculados a suas origens.
- Permitir 5 a 8 níveis para a maioria dos ramos e profundidade maior quando a obrigação, a entidade subordinada ou o tipo de documento justificar. O caminho completo deve passar pela validação do destino e preservar segmentos indispensáveis.

## Destinos fictícios

- `01 - CLIENTES/PESSOAS JURÍDICAS/ATIVOS/00041 - EMPRESA EXEMPLO/DEPARTAMENTO FISCAL/SIMPLES NACIONAL/DAS/2026/2026-01/2026-01 - DAS - RECALCULO 01.pdf`
- `01 - CLIENTES/PESSOAS JURÍDICAS/INATIVOS/00077 - EMPRESA EXEMPLO/DEPARTAMENTO PESSOAL/OBRIGAÇÕES TRABALHISTAS HISTÓRICAS/GFIP E SEFIP/2019/2019-02/`
- `01 - CLIENTES/PESSOAS FÍSICAS/IMPOSTO DE RENDA/CLIENTE EXEMPLO/DECLARAÇÕES/2026/`

Os exemplos suprimem códigos de alguns ramos para leitura. As regras versionadas definirão todos os identificadores analíticos. A homologação do vínculo utiliza cadastro fictício. O piloto sobre dados reais depende da autorização da raiz e da política de exclusões, com revisão individual dos ramos sem identificação segura.
