# Reorganizator Pro — diagnóstico do mapa documental

**MASDRA Contabilidade & Gestão Empresarial Ltda. · 1 de dezembro de 2026**

## Escopo e método

O arquivo informado, `MAPA_DRIVE_H.txt`, foi lido integralmente em Windows-1252. A análise reconheceu três linhas de cabeçalho e validou o recuo, a sequência de níveis e os ancestrais de todas as 32.580 entradas da árvore. A raiz é o nível zero. O relatório usa contagens e rótulos genéricos. O mapa e seus nomes internos ficam no local de origem.

A árvore contém diretórios. Informações sobre arquivos, tamanho, integridade, disponibilidade, permissões, acesso, sincronização e datas de documentos dependem de inventário posterior. Uma folha da árvore é uma pasta sem subpastas listadas e ainda pode conter arquivos.

## Estrutura e volume

| Medida | Resultado |
|---|---:|
| Tamanho do mapa | 1.310.715 bytes |
| Linhas analisadas | 32.583 |
| Caminhos de diretório distintos, fora a raiz | 32.580 |
| Ramos imediatos da raiz | 37 |
| Pastas sem subpastas listadas | 24.165 |
| Pastas com subpastas listadas, fora a raiz | 8.415 |
| Profundidade máxima | 14 níveis |
| Pastas entre 5 e 8 níveis | 22.119 (67,89%) |
| Pastas com 12 níveis ou mais | 123 |
| Maior caminho de diretório, em unidades UTF-16 | 259 |
| Caminhos de diretório com pelo menos 220 unidades | 507 |
| Caminhos de diretório com pelo menos 240 unidades | 182 |

| Nível | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Pastas | 37 | 547 | 2.139 | 5.692 | 5.436 | 6.835 | 6.818 | 3.030 | 1.412 | 444 | 67 | 84 | 35 | 4 |

Os dois maiores ramos concentram 25.038 diretórios, ou 76,85% do total. O primeiro, rotulado como clientes ou empresas, contém 14.559 diretórios e 53 filhos diretos, dos quais 44 seguem o padrão de cinco dígitos e hífen. O segundo, rotulado como inativos ou arquivados, contém 10.479 diretórios e 184 filhos diretos, dos quais 56 seguem esse padrão e 128 usam outros nomes.

Foram observados também ramos de nível superior com sinais de PF ou IRPF, produtores rurais ou ITR, empregadores domésticos, departamentos fiscal, contábil e pessoal, gestão do escritório, financeiro, contratos e backups. Dezenove dos 37 ramos, abrangendo 3.699 diretórios, ficaram na categoria de outros nomes ou revisão manual na triagem textual. Rótulos observados a qualquer nível também indicam modelos, base de conhecimento, tecnologia, histórico e possíveis áreas restritas.

## Identidade, aliases e competências

| Sinal heurístico | Resultado | Implicação |
|---|---:|---|
| Pastas com prefixo de cinco dígitos e hífen | 156 ocorrências, 101 prefixos distintos | Detectar candidatos em contexto, preservando zeros e rótulo original |
| Prefixos de cinco dígitos repetidos | 31 | Resolver no cadastro e no caminho de origem confirmado |
| Prefixos de cinco dígitos com rótulos diferentes | 29 | Bloquear associação se o vínculo permanecer ambíguo |
| Grupos de nomes irmãos equivalentes ao remover acentos e pontuação | 4 | Avisar na classificação e testar colisões no destino com a semântica do volume |
| Nomes no padrão mensal `MM-AAAA` ou equivalente | 8.072 | Aceitar aliases de separador com mês válido e evidência de competência |
| Nomes compostos somente por um ano reconhecido | 2.606 | Preservar classificação anual sem inventar mês |
| Nomes com `13-AAAA` ou separador equivalente | 151 | Revisar contexto e só aceitar décimo terceiro com evidência explícita |
| Nomes com mês por extenso e ano | 9 | Aceitar vocabulário português e validar a interpretação |

Foram localizados 3.956 nomes que apresentam o padrão mensal sob um ancestral com indício de obrigação e 894 rótulos de obrigação abaixo de um ancestral que começa por ano ou competência. Isso sustenta um destino canônico no formato **obrigação → exercício → competência** e a leitura das duas ordens no legado. Entre os 151 nomes com `13-AAAA` ou equivalente, 73 aparecem abaixo de um ramo com indício trabalhista e nenhum foi encontrado abaixo de um rótulo reconhecido explicitamente como décimo terceiro pela regra usada nesta análise. O contexto trabalhista sozinho é insuficiente para inferir parcela.

Ocorrências detectadas por nome incluem **GFIP/SEFIP (1.257)**, **eSocial (177)**, **DCTFWeb (163)**, **DAS (94)** e **FGTS Digital (56)**. Também aparecem DCTF sem Web, DEFIS, PGDAS, IRPF, ICMS, EFD e ECF. `E SOCIAL` aparece em 175 rótulos e `ESOCIAL` em dois. `DCTFWEB` aparece em 162 e `DCTF WEB` em um. O plano deve incluir GFIP/SEFIP em obrigações trabalhistas históricas e distinguir DCTF de DCTFWeb. As contagens são sinais em nomes e podem se sobrepor.

Os marcadores `RETIFICADO`, `PAGO`, `SEM MOVIMENTO` e `RECALCULADO` ou suas flexões aparecem, respectivamente, em 606, 403, 206 e 130 nomes de diretórios. A versão e o estado precisam permanecer disponíveis para revisão. O filtro lexical marcou 524 rótulos como potencialmente restritos. Filtros mais específicos sinalizaram 414 ocorrências relacionadas a certificado digital e nove a possíveis credenciais ou chaves privadas. Esses critérios usam vocabulários distintos e não devem ser somados. A natureza e a permissão dos itens ainda dependem de verificação autorizada.

## Implicações para a primeira versão

1. A classificação inicial deve usar famílias documentais e aliases do mapa, com homologação em exemplos fictícios. Casos fora de padrão permanecem disponíveis para revisão no aplicativo.
2. O cadastro deve aceitar vínculos explícitos de vários caminhos históricos à mesma entidade. O ramo de origem e o código validado sustentam o vínculo. Numeração de pastas funcionais, matrículas de funcionários e códigos de clientes têm contextos próprios.
3. A proposta deve manter áreas históricas em contexto quando o vínculo for confirmado. O acervo geral atende itens com pertencimento documental confirmado ao escritório ou a coleções históricas compartilhadas.
4. O simulador deve medir o destino completo, incluindo o nome do arquivo, e considerar o limite de cada segmento. Os 182 caminhos com 240 unidades ou mais já justificam um alerta de compatibilidade quando se acrescenta um arquivo. [Microsoft Learn — limites de caminhos](https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation)
5. A árvore atual e a proposta devem carregar ramos sob demanda. Profundidade é uma propriedade da estrutura, sem um teto global de 11 níveis.
