# Status da entrega

## Implementado nesta versão
- Motor de cálculo Decimal e testes unitários para casos de referência.
- Esquema SQLite, índices, foreign keys, WAL e banco inicial com 134 fornecedores e 14 parâmetros.
- Script de importação repetível por chave de fornecedor/parâmetro.
- API básica para login, dashboard, fornecedores (consulta), parâmetros (leitura/edição), atualizações, linhas, versionamento 409, finalização e exportação Excel.
- Sessão, hash Werkzeug, bloqueio após cinco falhas, token CSRF, cabeçalhos de segurança e verificação de acesso por dono para operações de atualização.
- Interface web inicial para login, dashboard, consulta de fornecedores, parâmetros, criação e edição básica de linhas.
- Exportação Excel com 33 colunas, topo, congelamento, filtro e aba Informados.
- Documentação de fórmulas, divergências, equivalência, execução dos testes e instruções de instalação.

## Pendente para atender integralmente ao Master.md
- CRUD completo de fornecedores, usuários e auditoria consultável.
- Permissões completas por perfil e objeto em todas as rotas; fluxo de duplicação como revisão e exclusão lógica.
- Grade operacional completa com os 33 campos, navegação por teclado, colagem em lote, autosave/debounce e validação por célula.
- Exportação final ainda precisa de validação ponta a ponta; metadados de usuário/data dos overrides e rótulos dinâmicos de acréscimos precisam ser concluídos.
- Migrações versionadas aplicadas por mecanismo formal (há esquema SQL versionado, mas a inicialização atual usa DDL idempotente).
- Testes de integração HTTP, CSRF, autenticação, permissões, concorrência, importação repetida e exportação.
- Execução independente no Excel 365 para confirmar os casos 1 e 2.
- Normalização de nomes de fornecedores sem diferenciar acentos; validações completas de todos os campos e limites.
- Recalcular e persistir snapshots de fornecedor de forma integral em todos os fluxos de edição/finalização.

## Decisões D1–D11
- D1: aplicado — H calculado pela regra anual; valor manual prevalece.
- D2: aplicado — AB texto livre.
- D3: aplicado — Decimal com precisão total; arredondamento somente na apresentação.
- D4: aplicado — Q com 7% fixos.
- D5: aplicado — busca literal sensível a maiúsculas.
- D6: aplicado — ano de referência congelado no cadastro da atualização.
- D7: parcialmente aplicado — fornecedor ausente retorna dependências nulas e finalização bloqueia linhas sem fornecedor.
- D8: aplicado como orientação de perfil — sem aprovação; gerente tem visão ampla. Cobertura de autorização ainda incompleta.
- D9: aplicado — margem antiga × fator, com campo de margem manual previsto no esquema.
- D10: aplicado — parâmetro Ajuste Mossoró cadastrado e sem uso no motor.
- D11: aplicado — sem limite artificial de linhas.
