# Hardening PriceFlow — 17/12/2026

## Escopo
Revisão do commit 72964a710082b2208e376a7f7b7dfaaa3da0c087 e implementação de
correções prioritárias. A planilha e a base anteriormente versionadas foram
confirmadas pelo proprietário como integralmente fictícias. O histórico Git não
foi reescrito. O banco não é mais distribuído; a planilha fictícia está em
tests/fixtures/demo.xlsx, separada do modelo vazio de exportação.

## Mudanças verificáveis
- Rotas divididas em domínios (catalog, dashboard, updates, items, exports);
  serviços de política de acesso, validação, cálculo persistido e transações.
- Edições de linha usam controle compare-and-swap por versão e transações
  BEGIN IMMEDIATE, incluindo criação de posições. Lotes finalizados não
  são alterados/excluídos; alterações de preço exigem uma revisão.
- Gerentes revisam lotes e não criam rascunhos. Operadores trabalham em seus
  lotes. Parâmetros e snapshots são preservados; consultas não recalculam
  nem gravam resultados.
- Valores comerciais são validados como Decimal, com limites; valores
  informados e alterações são rastreáveis nas novas entradas. Dados ausentes
  em registros antigos não são reconstruídos por suposição.
- Sessões revogáveis individualmente no servidor, limitação de tentativas
  reservada antes do hash, CSRF, CSP sem inline e segredo obrigatório.
- Migração versão 4 e integridade referencial; auditoria transacional com
  fila de entrega dos arquivos, retry via CLI.
- Importação repetível e validada; exportação usa modelo sem dados operacionais,
  rótulos dinâmicos e aba Informados com histórico rastreável.
- Interface mantém isolamento entre sessões, apresenta ações autorizadas,
  protege contra respostas obsoletas e melhora acessibilidade dos formulários.

## Validação
Base: 19 testes aprovados, 71% de cobertura de instruções. Nova suíte:
43 testes unitários e de integração aprovados; cobertura aproximadamente 80%.
Testes incluem concorrência de edições (200/409), posições únicas, valores
inválidos, RBAC, CSRF, revogação de cookie, imutabilidade, importação,
integridade, snapshot, exportação e fila de auditoria. A cópia da base legada
passou em integrity_check e foreign_key_check, preservando 2 usuários,
134 fornecedores, 7 lotes, 5 itens e 53 eventos de auditoria.
A importação da fixture criou 134 fornecedores e 14 parâmetros, sem duplicação
na repetição. Ruff (regras de erros), Node --check e pip-audit sem achados
conhecidos também foram executados.

O teste de navegador via Playwright foi adicionado, mas a execução local
não foi possível (binário Chromium ausente; CDN de download bloqueada).
O CI instala Chromium e exige a execução do teste em Python 3.11 e 3.12.
A existência do workflow não garante que tenha sido executado com sucesso.

## Limites e próximos passos
- Validar o Excel 365 independentemente: equivalência fiscal/comercial dos
  casos de referência e aparência dos arquivos reais.
- Executar testes end-to-end adicionais, acessibilidade e carga concorrente
  representativa; monitorar latência e contenção do escritor SQLite.
- Homologar a migração e restaurar um backup em ambiente equivalente à produção.
- Configurar TLS, firewall, proteção de segredos e rotina de cópias externas.
- Se crescer para várias instâncias ou volume elevado, avaliar PostgreSQL.
- A entrega de arquivo de auditoria é de pelo menos uma vez; duplicatas de
  entrega são identificáveis pelo ID, e o banco é a fonte de verdade.
- Melhorias de grade (colagem em lote, autosave) continuam como evolução de produto.
Não há certificação de ausência de vulnerabilidades nem garantia de nota 10/10.
