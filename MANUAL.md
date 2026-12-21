# Manual do Reorganizator Pro 0.2.0.dev9

O Reorganizator Pro lê uma pasta de documentos ou um mapa de pastas, propõe
onde cada documento deveria ficar e monta um plano de reorganização para
revisão. **Versão de desenvolvimento para pastas fictícias.** A etapa
Execução pode mover, renomear e enviar itens à Lixeira. O aplicativo
registra a leitura, as propostas, as decisões e o plano em um
catálogo próprio, e exporta o plano aprovado em CSV, JSON ou XLSX.

O processamento é local. Em uma pasta sincronizada, o cliente do Drive
pode propagar as alterações para a nuvem e outros dispositivos.

## 1. Requisitos

- Windows 10 ou 11, 64 bits.
- Cerca de 250 MB livres para o programa, além do espaço do catálogo.
- Não é preciso instalar Python nem outro programa.
- Não é preciso ser administrador.

## 2. Instalar

1. Receba o arquivo `ReorganizatorPro-<versão>-instalador.exe` e o código
   SHA-256 informado pelo responsável. No PowerShell, confira o código com
   `Get-FileHash .\ReorganizatorPro-<versão>-instalador.exe`. Os dois precisam
   ser iguais.
2. Abra o instalador. O programa não tem assinatura digital, então o Windows
   pode mostrar **O Windows protegeu o computador**. Só continue se o código
   SHA-256 conferiu: clique em **Mais informações** e em **Executar assim
   mesmo**.
3. Siga as telas. A instalação vale só para o seu usuário e fica em
   `%LOCALAPPDATA%\Programs\Reorganizator Pro`.
4. No fim, o menu Iniciar ganha a pasta **Reorganizator Pro**, com o
   aplicativo, este manual e as licenças.

Para atualizar, feche o aplicativo e rode o instalador da versão nova. O
catálogo é mantido e convertido automaticamente na primeira abertura.

## 3. Onde ficam os dados

O catálogo fica em `%LOCALAPPDATA%\ReorganizatorPro`, acessível só pelo seu
usuário. Ali estão as leituras, as propostas, as revisões e os planos. Os
arquivos exportados ficam onde você escolher.

O catálogo precisa estar em um disco local do computador, fora da pasta
que será lida. Para guardar uma cópia, feche o aplicativo e copie a pasta
inteira.

## 4. Usar o aplicativo

Abra **Reorganizator Pro** no menu Iniciar. A barra superior escolhe o
inventário, a classificação e o plano em uso. Use o menu lateral para
navegar. Passe o mouse sobre cada opção para ver o atalho. `F5` atualiza.

### Visão geral e Inventário

Visão geral mostra as propostas sem decisão e os últimos inventários.
Selecione uma origem recente para abrir os detalhes em Inventário.

- **Nova varredura** lê os metadados de uma pasta. A varredura não
  abre o conteúdo dos arquivos. Escolha uma pasta que você está autorizado
  a ler.
- **Pausar varredura** e **Retomar varredura** interrompem e continuam a
  leitura. Fechar a janela no meio da varredura também pausa.
- **Importar mapa TXT…** lê um mapa gerado com `TREE /A`, sem acessar as
  pastas. Nesse modo, tamanhos e pastas vazias aparecem como indisponíveis.
- **Comparar varreduras…** mostra o que mudou entre duas leituras da mesma
  pasta.
- **Classificar inventário** gera as propostas de destino.
- **Simular plano…** monta o plano a partir das propostas.

### Duplicidades

Use **Consultar duplicidades** para localizar indícios. Nomes semelhantes
não comprovam conteúdo idêntico. **Calcular hash…** lê o conteúdo de
arquivos locais elegíveis mediante solicitação e dentro dos limites escolhidos.

### Explorador

Mostra lado a lado a árvore atual e a árvore proposta. Use **Buscar** para
encontrar um arquivo ou pasta pelo nome.

### Classificação

Lista as propostas, com filtros por estado, cliente, departamento,
exercício, competência, categoria e caminho. Selecione propostas e use
**Aceitar seleção** ou **Rejeitar seleção…**. **Corrigir…** muda a categoria e o
destino de uma proposta. **Propor revisão de regra…** registra uma sugestão
para o administrador das regras. O painel inferior mostra a justificativa e
o histórico de cada proposta.

A classificação nunca escolhe o cliente por semelhança de nome. Pastas sem
vínculo conferido no cadastro ficam para revisão manual.

### Simulação

Lista as operações do plano. **Revalidar** confere de novo a origem e o
destino. **Aprovar selecionadas…** e **Aprovar todas…** mostram uma prévia
com um código de conferência antes de gravar a decisão. **Ajustar
destino…** muda o destino de uma operação. **Exportar…** grava o plano em
CSV, JSON ou XLSX, sempre em um arquivo novo.

Aprovar uma operação apenas registra a decisão. Nenhum arquivo é movido.

### Execução e Conferência

Use apenas uma árvore fictícia autorizada em **Configurações**. Confira
os caminhos e o plano aprovado. Revise separadamente os envios à Lixeira.
Em **Prévia e execução do lote**, leia os riscos e confira o código antes
de confirmar. Pausar ou cancelar interrompe o lote após a operação atual.
Selecione um lote para consultar o histórico, recuperar ou reverter quando
disponível. A restauração depende da disponibilidade dos itens na Lixeira.

Em **Conferência**, compare duas pastas ou confira um lote transferido.
Revise as divergências e exporte o relatório antes de decidir sobre a origem.

### Configurações

Em **Tema**, escolha **Claro** ou **Escuro**. A mudança é imediata e a
preferência é salva para as próximas sessões do usuário do Windows.

Mostra o catálogo em uso e permite **Abrir outro catálogo…**. Também
permite escolher a pasta de regras e o cadastro de clientes. **Validar e
revisar alterações** mostra o que muda em relação às regras padrão antes
de ativá-las. A política de exclusões aparece só para consulta.

## 5. Linha de comando

O mesmo programa tem uma versão de linha de comando, para quem prefere o
PowerShell:

```powershell
$rp = "$env:LOCALAPPDATA\Programs\Reorganizator Pro\reorganizator.exe"
& $rp --versao
& $rp varrer 'C:\Pasta autorizada'
& $rp relatorio 1
& $rp --help
```

As respostas saem em JSON. `--formato csv` muda a saída dos relatórios de
inventário e da comparação.

## 6. Google Drive para computador

A varredura funciona na unidade do Google Drive (por exemplo `G:`), com
estes cuidados:

- Arquivos só on-line continuam só on-line: a varredura não os baixa.
- Documentos e Planilhas Google aparecem como `referencia_nativa`, sem
  tamanho.
- Atalhos criados no Google Drive aparecem como arquivos comuns. O Windows
  não oferece como diferenciá-los nesta versão.
- Ao fechar e abrir o Google Drive, compare leituras da mesma conta. O
  aplicativo recusa comparar contas diferentes.

## 7. Desinstalar

Use **Configurações do Windows › Aplicativos › Aplicativos instalados ›
Reorganizator Pro › Desinstalar**. O catálogo em
`%LOCALAPPDATA%\ReorganizatorPro` é mantido. Apague essa pasta à mão se
quiser remover também os dados.

## 8. Problemas comuns

| Situação | O que fazer |
|---|---|
| "Falha no acesso à origem ou ao catálogo local protegido." | Confira se a pasta existe, se você tem acesso a ela e se o catálogo está em um disco local. |
| "O arquivo de saída já existe e não foi substituído." | Escolha outro nome. A exportação nunca sobrescreve. |
| A varredura terminou como `parcial`. | Algumas pastas não puderam ser lidas. O relatório mostra quantas e por quê. Corrija o acesso e faça nova varredura. |
| O aplicativo pede para simular de novo. | Houve revisão de propostas depois do plano. Simule outra vez. |

## 9. Licenças

O Reorganizator Pro usa componentes de código aberto, listados com suas
licenças na pasta `licencas`, dentro da pasta de instalação e no atalho
**Licenças** do menu Iniciar. A interface usa o Qt e o PySide6 sob a
LGPL versão 3.
