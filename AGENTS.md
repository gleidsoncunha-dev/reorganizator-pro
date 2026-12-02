# Instruções do projeto Reorganizator Pro

- Leia `C:\PROJETOS\AGENTS.md`, o [PRD](PRD.md), a [SPEC](SPEC.md), o [plano de classificação](PLANO_CLASSIFICACAO.md) e o [handoff](ROADMAP.md) antes de modificar o projeto. Instruções explícitas do usuário prevalecem.
- Comunique-se em português do Brasil. Use nomes técnicos existentes e descreva critérios verificáveis.
- O produto é local, em Python para Windows x64. Separe domínio, banco, sistema de arquivos e interface. Use consultas parametrizadas, migrações numeradas e alterações pequenas.
- O fluxo normal inventaria, classifica e simula. Ele só grava dados internos em destinos locais autorizados. A etapa 6 executa exclusivamente no laboratório NTFS criado pela própria CLI, com catálogo, plano e arquivos fictícios vinculados. A abertura ou aprovação de plano no catálogo comum só registra decisões.
- Use árvores e documentos fictícios nos testes. Para experimentos do provedor, utilize ambiente isolado e autorizado. Nunca inclua nomes, arquivos de clientes, mapas reais, snapshots, catálogos, logs, relatórios ou credenciais no repositório.
- Acesso a arquivos, hash e futura movimentação obedecem aos limites da SPEC. A classificação nunca atribui cliente por semelhança de nome. Preserve zeros, vínculo, competência e contexto.
- Instalação pública, publicação, mudanças de infraestrutura ou produção, ações remotas, commits, pushes e merges dependem da autorização aplicável. Nenhum comando de migração opera sobre o Drive real sem autorização explícita e evidência de homologação.
- Execute Ruff e pytest quando a base existir. Registre verificações, falhas, decisões, limitações e próximos passos no roadmap. Relate local, homologação, empacotamento e publicação pelo estado efetivamente verificado.
