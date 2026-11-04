### 1. Papel e regras de ouro

Atue como Engenheiro de Software Sênior, Arquiteto de Software e QA Engineer Sênior. Construa o PriceFlow, uma aplicação web funcional que substitui a planilha PLANILHA DE CÁLCULOS AUTOMÁTICA - v3.2.2.xlsx.

- A fidelidade matemática à planilha é o requisito mestre. Não invente, simplifique nem "corrija" fórmulas. Divergência suspeita: implemente como a planilha faz e registre em docs/divergencias.md.
- As seções 4 e 5 são a fonte de verdade das fórmulas. Se o arquivo contradisser essas seções, o arquivo vence e a diferença vai para docs/divergencias.md.
- Não entregue protótipo. Entregue banco de dados, cálculo no backend, validações, interface, histórico, exportação Excel, testes e documentação.
- Diante de uma ambiguidade, use o padrão da seção 17, registre e siga em frente. Só pare para perguntar se a dúvida não estiver na seção 17 e puder mudar um preço calculado.
- Não declare um teste aprovado sem executá-lo. Reporte a saída real do pytest.

### 2. Contexto, objetivo e escopo

A planilha tem três abas: MODELO-V2 (tabela operacional de 33 colunas, cabeçalhos na linha 7, dados nas linhas 8 a 206), Tabela-V2 (134 fornecedores) e Config (14 parâmetros). O uso é a atualização diária de preços de venda, por 2 a 5 usuários, com 50 a 100 produtos por dia. Os preços atuais são consultados manualmente no ERP e digitados na coluna Z; não há integração.

Módulos: Dashboard, Atualizações de preços (tabela operacional), Fornecedores, Parâmetros globais, Usuários, Auditoria, exportação Excel e histórico.

Fora do escopo: integração com ERP, RPA, IA, microsserviços, aplicativo mobile, nuvem, fluxo de aprovação e qualquer indicador calculado em AB \[D2, D8\].

### 3. Stack e ambiente

- Frontend: HTML5, CSS3 e JavaScript puro, sem etapa de build, responsivo, falando com a API REST em JSON.
- Backend: Python 3.11 ou superior e Flask, em camadas routes, services e repositories. Todo cálculo oficial roda no backend; o JavaScript nunca calcula preços. Valide toda entrada recebida.
- Banco: SQLite com PRAGMA foreign\_keys = ON, journal\_mode = WAL e busy\_timeout, SQL parametrizado e migrações versionadas em database/migrations.
- Bibliotecas: openpyxl, decimal (biblioteca padrão), Werkzeug, Flask-WTF ou token CSRF próprio, pytest e waitress como servidor WSGI para a rede local.
- Não use como dependência: React, Vue, Angular, Node.js, PostgreSQL, Firebase ou serviços externos.
- O projeto roda em Linux e Windows. O README traz o passo a passo nos dois sistemas e a configuração é feita por arquivo .env.

### 4. Mapa verificado da aba MODELO-V2 (33 colunas, ordem original)

Notação: ANO é o ano de referência da atualização \[D6\]. Percentuais do fornecedor estão em pontos percentuais (6,5 significa 6,5% e a fórmula divide por 100). Percentuais de Config estão em fração (0,08 significa 8%). Os nomes abaixo são os cabeçalhos reais da linha 7.

| Col. | Cabeçalho | Tipo | Regra |
| --- | --- | --- | --- |
| A | Nº | gerada | Sequência 1..n criada pelo sistema (na planilha é texto fixo) |
| B | REFERÊNCIA | entrada, texto | Alerta se duplicada na mesma atualização; destaque quando H ≠ 0 |
| C | N/I | calculada | Origem do fornecedor de D; vazio se D vazio; "-" se D não existe no cadastro |
| D | FORNECEDOR | entrada | Seleção no cadastro, gravada por ID |
| E | ANO DA ULTIMA ENTRADA | entrada, inteiro | Usado apenas na regra de H |
| F | OBS | entrada, texto | Texto livre; a regra de H procura "10% AO ANO" ou "10%/ANO" |
| G | CUSTO ANTIGO (R$) | entrada, decimal | Base da regra de H |
| H | PR. UNIT. (R$) | calculada + valor informado \[D1\] | Se E ou F vazios: 0. Se F contém a palavra-chave: G × (1 + 0,10 × (ANO − E + 1)). Senão: 0. Valor efetivo = informado, se existir; senão o calculado. Alerta quando G > H |
| I | IPI (%) | do fornecedor | Vazio se D não existe |
| J | VR. IPI | calculada | H × I / 100 |
| K | TOTAL CUSTO FABRICA | calculada | H + J |
| L | FRETE / DESCONTO (%) | do fornecedor | Pode ser negativo |
| M | SIMPLES (%) | do fornecedor |  |
| N | VR. ICMS ST (ATACADO) | calculada | K × (1 + L/100) × ICMS Atacado (Nacional se C = "N"; qualquer outro valor usa Importado) |
| O | VR. ICMS ST (M/B) | calculada | K × (1 + L/100) × ICMS M/B (mesma regra de origem de N) |
| P | VR. ICMS ST (RECIFE) | calculada | Se C = "I": K × (1 + L/100) × Fator ST Importado × ICMS Recife − H × Crédito Importado. Qualquer outro valor usa os parâmetros Nacionais |
| Q | VR. ICMS ST (MOSSORÓ) | calculada | (H + K × L/100) × 0,07, com 7% fixo \[D4\]. Nenhuma coluna a utiliza |
| R | TOTAL CUSTO AQUIS. (ATACADO) | calculada | K + K × L/100 + K × M/100 + N |
| S | TOTAL CUSTO AQUIS. (M/B) | calculada | K + O + (se L ≠ 0: K × L/100 + K × M/100; senão 0) |
| T | TOTAL CUSTO AQUIS. (MOSSORÓ) | calculada | K + K × L/100 + K × M/100 − K × Crédito (Nacional se C = "N"; senão Importado). Não usa Q |
| U | TOTAL CUSTO AQUIS. (RECIFE) | calculada | K + K × L/100 + K × M/100 + P |
| V | MARGEM ORIGINAL | do fornecedor | Margem antiga |
| W | MARGEM (%) | do fornecedor | Margem vigente \[D9\] |
| X | FRETE SAÍDA (%) (ATACADO) | entrada, padrão 0 | Usada em AC |
| Y | FRETE SAÍDA (%) (M/B) | entrada, padrão 0 | Nenhuma fórmula a utiliza |
| Z | PREÇO ATUAL ATACADO | entrada, decimal | Digitada após consulta ao ERP; alimenta somente AA |
| AA | PREÇO ATUAL MATRIZ | calculada + sobrescrita | Z × (1 + Acréscimo Matriz); com Z vazio o resultado é 0 |
| AB | ANOTAÇÕES | entrada, texto | Texto livre, sem fórmula \[D2\] |
| AC | PREÇO SUGERIDO ATACADO | calculada | Se W ≤ 0: 0. Senão, B0 = R × (1 + W/100); se X > 0: B0 / ((100 − X)/100); senão B0 |
| AD | PREÇO B ATACADO (+10%) | calculada | AC × (1 + Acréscimo Preço B); rótulo gerado do parâmetro |
| AE | PREÇO SUGERIDO MATRIZ (+8%) | calculada | AC × (1 + Acréscimo Matriz); rótulo gerado do parâmetro |
| AF | PREÇO B MATRIZ (+10%) | calculada | AE × (1 + Acréscimo Preço B) |
| AG | PREÇO RECIFE | calculada | AE × (1 + Preço Recife) |

A cadeia que forma o preço é H → J → K → N → R → AC → (AD, AE) → (AF, AG). As colunas O, P, Q, S, T, U, V e Y são informativas: calcule e exiba todas, mas nenhuma alimenta preço. Na planilha, qualquer erro de cálculo vira célula vazia (IFERROR); veja a regra de vazios na seção 5.

O topo da planilha é um documento impresso e assinado: título "CÁLCULO DOS PREÇOS DE VENDA", "ATUALIZAÇÃO DIÁRIA - \[DATA\]", campos "Ass." e "DATA" acima de AC e AF, e o bloco "SUGESTÃO DE PREÇOS - FILIAIS" sobre AC:AG. A exportação precisa reproduzi-lo (seção 10).

### 5. Semântica de cálculo

- Implemente tudo em app/services/calculation\_service.py, como funções puras sem acesso a banco nem ao relógio: calcular\_linha(entradas, fornecedor, parametros, ano\_referencia) devolve todas as colunas calculadas.
- Use Decimal com precisão 28 e nenhuma quantização intermediária, porque a planilha não usa ROUND. Para exibir e exportar, use formato de 2 casas (ROUND\_HALF\_UP apenas na apresentação) \[D3\]. Nunca use float; a API trafega decimais como string.
- Célula numérica vazia vale 0, como no Excel (por exemplo, Z vazio dá AA = 0). Fornecedor vazio ou inexistente deixa I, L, M, V, W e todas as colunas que dependem deles vazias, não zeradas \[D7\].
- Guarde percentuais na unidade original (fornecedor em pontos percentuais, Config em fração) e converta só dentro da fórmula.
- A busca da palavra-chave de H diferencia maiúsculas de minúsculas, como o FIND da planilha \[D5\].
- O ano de referência é o ano da data de referência da atualização, congelado ao criar \[D6\]. Nos testes, passe o ano como argumento.
- A cada gravação de linha, recalcule a linha inteira no backend e devolva entradas, valores calculados e valores efetivos.
- Antes de codificar, gere docs/spec\_formulas.md (coluna, fórmula, dependências) lendo o arquivo .xlsx e confira com a seção 4. Onde divergirem, o arquivo vence e a diferença vai para docs/divergencias.md.

### 6. Parâmetros globais (aba Config)

| Categoria | Parâmetro | Valor inicial | Usado em |
| --- | --- | --- | --- |
| Comercial | Fator Margem | 0,724 | Somente no cadastro de fornecedores: margem = margem antiga × fator \[D9\] |
| Comercial | Acréscimo Matriz | 0,08 | AA, AE |
| Comercial | Acréscimo Preço B | 0,10 | AD, AF |
| Fiscal | ICMS Atacado Nacional | 0,1313 | N |
| Fiscal | ICMS Atacado Importado | 0,1489 | N |
| Fiscal | ICMS M/B Nacional | 0,21 | O |
| Fiscal | ICMS M/B Importado | 0,24 | O |
| Fiscal | ICMS Recife | 0,205 | P |
| Fiscal | Crédito Nacional | 0,07 | P, T |
| Fiscal | Crédito Importado | 0,04 | P, T |
| Fiscal | Fator ST Nacional | 2,0095 | P |
| Fiscal | Fator ST Importado | 2,0743 | P |
| Comercial | Preço Recife | 0,12 | AG |
| Comercial | Ajuste Mossoró | 0,20 | Nenhuma fórmula da v3.2.2 \[D10\] |

O módulo lista os parâmetros por categoria, edita com confirmação e valida o valor (percentuais entre 0 e 1; fatores maiores que 0). Cada alteração guarda valor anterior, responsável, data e hora. Os valores ficam no SQLite e não aparecem fixos no código, exceto o 7% da coluna Q, que replica a planilha \[D4\]. Cada atualização guarda um snapshot dos parâmetros que usou, e mudar um parâmetro nunca altera uma atualização já existente.

### 7. Fornecedores (aba Tabela-V2)

A tabela FORNECEDORES da planilha (A1:G135) tem 134 fornecedores: 110 nacionais (N) e 24 importados (I), sem duplicidades.

| Campo | Unidade | Regra de validação |
| --- | --- | --- |
| Fornecedor | texto | Único, sem diferenciar maiúsculas nem acentos |
| Origem | N ou I | Obrigatório |
| IPI | pontos percentuais | 0 a 100 (valores existentes: 0; 2,6; 3,25; 5,2; 6,5) |
| Simples | pontos percentuais | 0 a 100 (valores existentes: 0 e 5) |
| Frete / desconto | pontos percentuais | −100 a 100; aceita negativo (CONTINENTAL = −38; demais de 0 a 13) |
| Margem antiga | pontos percentuais | 0 a 1000 |
| Margem manual (opcional) | pontos percentuais | 0 a 1000 |

A margem vigente é a manual, se existir; senão, margem antiga × Fator Margem \[D9\]. Na planilha, 111 margens são a fórmula G × FatorMargem e 23 são constantes (47,06 e 50,68); todas coincidem com margem antiga × 0,724.

Funcionalidades: listagem, busca por nome, filtro por origem, ordenação, cadastro, edição, inativação com confirmação, prevenção de duplicidade e histórico de alterações (valor anterior, novo, responsável, data e hora). Um fornecedor inativo sai da seleção, mas continua visível nas atualizações antigas. Cada linha de atualização referencia o fornecedor por ID e guarda um snapshot dos seus dados (nome, origem, IPI, Simples, frete, margem antiga e margem vigente).

### 8. Entradas, valores informados e alertas

- Entradas diretas: B, D, E, F, G, X, Y, Z e AB.
- Valor calculado com valor informado por cima: H \[D1\] e AA.
- Todas as outras colunas são somente leitura.
- Para H e AA, guarde separadamente o valor calculado, o valor informado, o valor efetivo, o usuário e a data e hora do valor informado. O valor efetivo é o informado, se existir; senão o calculado. Nunca descarte o calculado. Um botão "voltar ao calculado" remove o valor informado.
- Em H, informar o preço é o uso normal e não gera aviso. Em AA, a interface marca visualmente que existe valor informado.
- Z é digitada após a consulta ao ERP, com duas casas decimais, e o sistema registra quem a informou e quando. Alterar Z recalcula somente AA. Z nunca é preenchida por fórmula, pelo fornecedor nem por H. H é o custo unitário do fornecedor; Z é o preço de venda atual no ERP.
- AB é texto livre, sem cálculo \[D2\].
- X aceita 0 ≤ X < 100, com padrão 0.

Alertas equivalentes às formatações condicionais da planilha, sempre visuais e sem bloquear o salvamento: B duplicada na mesma atualização; B destacada quando H ≠ 0 (provavelmente marca linha já precificada; trate como hipótese e registre); H destacada quando G > H, isto é, o custo caiu.

### 9. Tela de atualização de preços

- Grade com as 33 colunas na ordem original e com os cabeçalhos reais da seção 4: cabeçalho fixo, rolagem horizontal, formato monetário de 2 casas, formato percentual, colunas editáveis distintas das calculadas, marca de valor informado e destaque do campo alterado.
- Recursos: adicionar, editar, excluir e duplicar linha; escolher fornecedor por busca; recálculo automático da linha; navegar por teclado (setas, Tab e Enter); colar várias células nas colunas editáveis; buscar por referência e por fornecedor; filtrar e ordenar; salvar automaticamente com debounce de cerca de 600 ms, com indicador "salvando, salvo ou erro"; mostrar a validação por célula.
- Um rascunho pode ser salvo com linhas incompletas.
- Concorrência: cada linha tem um número de versão enviado a cada gravação. Se a versão mudou, a API responde 409 com a linha atual e a interface mostra o conflito, sem sobrescrever.
- Renderize texto de usuário apenas com textContent, nunca com innerHTML.
- Desempenho: recalcular e gravar uma linha em menos de 300 ms; 200 linhas ou mais, sem limite fixo \[D11\].
- Layout limpo, cores frias, menu lateral (Dashboard, Atualizações de preços, Fornecedores, Configurações globais, Usuários, Auditoria) e cabeçalho com o usuário autenticado. O Dashboard mostra dados reais do SQLite: fornecedores ativos, atualizações em rascunho e finalizadas, produtos cadastrados, últimas atualizações e atividade recente. Nenhum dado fictício e nenhum botão sem função.

### 10. Ciclo de vida e exportação

Estados: rascunho e finalizada. Fluxo: criar a atualização (título e data de referência), adicionar produtos, preencher, conferir, salvar o rascunho, finalizar e exportar.

- Finalizar exige fornecedor válido em todas as linhas \[D7\]. Linha com custo efetivo 0 gera aviso, não bloqueio.
- Uma atualização finalizada é imutável, com seus dados, snapshots e resultados. Para corrigir, "duplicar como nova revisão" cria um rascunho novo ligado à original. A exclusão de rascunhos é lógica.

Exportação com openpyxl, sempre a partir dos valores persistidos, nunca de fórmulas do Excel:

- 33 colunas com os cabeçalhos originais; os rótulos de AD, AE e AF vêm dos parâmetros gravados na atualização.
- Topo igual ao da planilha: título "CÁLCULO DOS PREÇOS DE VENDA", "ATUALIZAÇÃO DIÁRIA" com a data de referência, campos "Ass." e "DATA" em branco para assinatura e o bloco "SUGESTÃO DE PREÇOS - FILIAIS" sobre AC:AG.
- Números gravados como números, com formato de 2 casas, larguras ajustadas, cabeçalho congelado e filtros ativos. H e AA exportam o valor efetivo.
- Uma aba extra "Informados" lista, para H e AA, o valor calculado, o valor informado, o usuário e a data e hora.
- Todo texto vindo de usuário é gravado como string explícita (data\_type "s"), porque o openpyxl converte texto iniciado por "=" em fórmula.
- Nome do arquivo: priceflow\_AAAA-MM-DD\_titulo.xlsx.

### 11. Banco de dados

Regras gerais: grave valores monetários, percentuais e fatores como TEXT decimal e converta com Decimal. Datas em UTC, formato ISO 8601. Declare chaves estrangeiras, UNIQUE, CHECK e índices. Use exclusão lógica. Entradas e resultados ficam em colunas tipadas; JSON só para snapshots congelados que nunca são consultados por coluna. Operações que mudam várias linhas rodam em transação.

| Tabela | Campos mínimos |
| --- | --- |
| users | id, name, username (único), password\_hash, role (administrador, operador ou gerente), active, failed\_logins, locked\_until, created\_at, updated\_at |
| suppliers | id, name (único, sem diferenciar maiúsculas), origin (N ou I), ipi, simples, freight, margin\_old, margin\_manual (opcional), active, created\_at, updated\_at |
| supplier\_history | id, supplier\_id, changed\_by, changed\_at, old\_values, new\_values |
| global\_settings | id, category, key (único), name, value, unit, description, updated\_by, updated\_at |
| global\_settings\_history | id, setting\_id, old\_value, new\_value, changed\_by, changed\_at |
| price\_updates | id, title, reference\_date, reference\_year, status, revision\_of (opcional), created\_by, created\_at, finalized\_by, finalized\_at, settings\_snapshot, engine\_version |
| price\_update\_items | id, update\_id, position, supplier\_id, supplier\_snapshot, reference, input\_year, input\_obs, input\_old\_cost, input\_h\_manual, input\_z, z\_entered\_by, z\_entered\_at, input\_x, input\_y, input\_aa\_manual, note\_ab, version, deleted\_at, created\_at, updated\_at |
| price\_update\_item\_values | item\_id, column\_code, calculated, effective (uma linha por coluna calculada) |
| overrides | id, item\_id, column\_code (H ou AA), value, set\_by, set\_at, removed\_by, removed\_at |
| audit\_logs | id, user\_id, action, entity, entity\_id, old\_values, new\_values, ip, created\_at |

### 12. Autenticação, perfis e segurança

| Funcionalidade | Administrador | Operador | Gerente |
| --- | --- | --- | --- |
| Consultar fornecedores e parâmetros | Sim | Sim | Sim |
| Cadastrar, editar e inativar fornecedores | Sim | Não | Não |
| Alterar parâmetros | Sim | Não | Não |
| Criar atualização | Sim | Sim | Sim |
| Editar e finalizar rascunho | Todos | Apenas os próprios | Apenas os próprios |
| Consultar, exportar e duplicar atualizações | Todas | Apenas as próprias | Todas |
| Gerenciar usuários e ver auditoria | Sim | Não | Não |

Requisitos de segurança:

- Hash de senha do Werkzeug, mínimo de 10 caracteres, bloqueio temporário após 5 falhas de login e expiração da sessão por inatividade (padrão de 60 minutos, configurável).
- Cookies HttpOnly e SameSite=Lax, com Secure em produção.
- CSRF em formulários e no cabeçalho X-CSRFToken das chamadas fetch.
- Controle de acesso por rota e por objeto: o servidor confere o dono do rascunho e nunca confia no ID enviado pelo cliente.
- Content-Security-Policy restritiva sem script inline, mais X-Content-Type-Options, X-Frame-Options e Referrer-Policy.
- Erros sem stack trace para o cliente; logs com rotação e sem dados sensíveis.
- Segredos em .env fora do repositório e nenhuma senha padrão. O primeiro administrador é criado por um comando (flask create-admin) que pede a senha.
- CRUD mínimo de usuários: criar, redefinir senha, ativar ou desativar e trocar perfil.
- Comando flask backup, que usa a API de backup do sqlite3, e a restauração documentada no README.
- Toda ação relevante vai para audit\_logs: login, alterações de fornecedor e parâmetro, edição de Z, valores informados, finalização e exportação.

### 13. Importação inicial

scripts/import\_excel.py importa a aba Tabela-V2 (134 fornecedores) e a aba Config (14 parâmetros). Não importa linhas da MODELO-V2, que está vazia.

- Leia os valores com openpyxl (data\_only=True) e converta para Decimal a partir do texto da célula, nunca de float.
- Para a margem, importe a margem antiga e confirme que margem antiga × Fator Margem coincide com a margem da planilha; registre qualquer diferença.
- Valide campos, trate células vazias e aceite frete negativo.
- A reexecução é segura: atualiza por nome ou chave e nunca duplica.
- Termine com um resumo (inseridos, atualizados, rejeitados e o motivo) e grave os erros em arquivo.
- Resultado esperado com a v3.2.2: 134 fornecedores (110 N e 24 I) e 14 parâmetros.

### 14. Testes e casos de referência

Crie um teste unitário para cada coluna calculada e testes de integração para: fornecedores, parâmetros, criação e edição de atualização, Z, H informado, AA informado, remoção do valor informado, versão e conflito 409, finalização, imutabilidade com snapshots, duplicar como nova revisão, exportação (33 colunas, formatos e texto iniciado por "=" neutralizado), importação repetida, autenticação, bloqueio de login, CSRF e permissões por perfil e por objeto.

Testes da coluna Z: aceita 2 casas decimais; rejeita texto e valor negativo; não deriva de H; não muda quando o fornecedor muda; alterar Z recalcula AA; persiste ao reabrir; é exportada; fica na auditoria.

**Casos de referência.** Parâmetros iniciais da seção 6. Os valores esperados foram calculados a partir da transcrição das fórmulas da seção 4, não a partir do Excel: confirme ao menos os casos 1 e 2 numa planilha com Excel 365 e marque "confirmado no Excel" no relatório.

| Caso | Fornecedor (origem, IPI, Simples, frete, margem antiga) | H | X | Z |
| --- | --- | --- | --- | --- |
| 1 | ARCA (N, 6,5; 0; 10; 100) | 100,00 | 0 | 150,00 |
| 2 | ENGEPEÇAS (I, 0; 0; 12; 70) | 250,50 | 0 | 400,00 |
| 3 | B&O (N, 0; 0; 0; 50), frete zero | 80,00 | 0 | vazio |
| 4 | CONTINENTAL (N, 0; 0; −38; 70), frete negativo | 100,00 | 0 | vazio |
| 5 | ARCA, com frete de saída | 100,00 | 5 | vazio |
| 6 | Sintético (N, 3,25; 5; 10; 70), IPI e Simples juntos | 100,00 | 0 | vazio |

| Coluna | Caso 1 | Caso 2 | Caso 3 | Caso 4 | Caso 5 | Caso 6 |
| --- | --- | --- | --- | --- | --- | --- |
| W | 72,40 | 50,68 | 36,20 | 50,68 | 72,40 | 50,68 |
| J | 6,50 | 0,00 | 0,00 | 0,00 | 6,50 | 3,25 |
| K | 106,50 | 250,50 | 80,00 | 100,00 | 106,50 | 103,25 |
| N | 15,38 | 41,78 | 10,50 | 8,14 | 15,38 | 14,91 |
| O | 24,60 | 67,33 | 16,80 | 13,02 | 24,60 | 23,85 |
| P | 41,26 | 109,28 | 27,36 | 18,54 | 41,26 | 39,79 |
| Q | 7,75 | 19,64 | 5,60 | 4,34 | 7,75 | 7,72 |
| R | 132,53 | 322,34 | 90,50 | 70,14 | 132,53 | 133,65 |
| S | 141,75 | 347,89 | 96,80 | 75,02 | 141,75 | 142,59 |
| T | 109,70 | 270,54 | 74,40 | 55,00 | 109,70 | 111,51 |
| U | 158,41 | 389,84 | 107,36 | 80,54 | 158,41 | 158,52 |
| AC | 228,48 | 485,69 | 123,27 | 105,69 | 240,51 | 201,38 |
| AD | 251,33 | 534,26 | 135,59 | 116,26 | 264,56 | 221,52 |
| AE | 246,76 | 524,55 | 133,13 | 114,14 | 259,75 | 217,49 |
| AF | 271,44 | 577,01 | 146,44 | 125,56 | 285,73 | 239,24 |
| AG | 276,38 | 587,50 | 149,10 | 127,84 | 290,92 | 243,59 |
| AA | 162,00 | 432,00 | 0,00 | 0,00 | 0,00 | 0,00 |

Precisão total do caso 1: P = 41,259649625; AC = 228,48481458; AE = 246,7635997464; AG = 276,375231715968.

Caso 7, regra de H com ano de referência 2026: G = 100, E = 2024 e F = "10% AO ANO" dão H = 130,00. F = "10% ao ano" (minúsculas), E vazio ou F vazio dão H = 0.

Comparação: igualdade exata nas 2 casas e diferença absoluta de no máximo 1e-9 na precisão total. Gere docs/equivalencia.md com campo, valor esperado, valor do sistema, diferença absoluta, diferença percentual, causa provável e a coluna "confirmado no Excel".

### 15. Entrega por marcos

Cada marco termina com o pytest executado e um resumo de três linhas (feito, pendente, riscos). Não avance com teste falhando.

| Marco | Conteúdo | Portão |
| --- | --- | --- |
| M0 | Ler o .xlsx; gerar docs/spec\_formulas.md e docs/divergencias.md; comparar com a seção 4 | Documentos gerados |
| M1 | calculation\_service.py com testes de todas as colunas | Casos 1 a 7 passam |
| M2 | Esquema e migrações, login, perfis, usuários, fornecedores, parâmetros, importação e auditoria | Testes de permissões e importação |
| M3 | API de atualizações: itens, versão, valores informados, Z, finalização, revisão e snapshots | Testes de integração e de imutabilidade |
| M4 | Interface: layout, dashboard, fornecedores, parâmetros, usuários, auditoria e grade | Roteiro manual no README e testes de rota |
| M5 | Exportação, relatório de equivalência, README para Linux e Windows, requirements.txt, .env.example e ZIP | Todos os critérios da seção 16 |

Estrutura sugerida: app/ (config, database, models, routes, services, repositories, templates, static), database/ (schema e migrations), scripts/import\_excel.py, tests/, docs/, instance/, run.py. Ajuste se necessário, mantendo rotas, regras de negócio, persistência e interface separadas.

### 16. Critérios de aceitação

1. O sistema inicia pelo README em Linux e Windows e cria o banco sozinho.
2. A importação traz 134 fornecedores e 14 parâmetros da v3.2.2, e repeti-la não duplica nada.
3. A grade mostra as 33 colunas com os cabeçalhos reais.
4. Os casos de referência 1 a 7 passam na tolerância definida.
5. Z digitada é preservada, altera somente AA e é auditada.
6. H e AA aceitam valor informado, mostram o calculado e voltam ao calculado.
7. AB é texto livre.
8. Uma atualização finalizada não muda quando fornecedor ou parâmetro mudam depois.
9. "Duplicar como nova revisão" funciona.
10. A exportação reproduz o topo da planilha, as 33 colunas, os formatos e a aba "Informados", sem injeção de fórmula.
11. As permissões da seção 12 valem por rota e por objeto.
12. A auditoria registra as ações da seção 12.
13. Não há botão sem função nem dado fictício no Dashboard.
14. docs/divergencias.md e docs/equivalencia.md existem e refletem testes realmente executados.
15. O pytest passa e sua saída real vai para o relatório final.

### 17. Decisões assumidas (padrão)

Use estes padrões sem perguntar. Se algum estiver errado para o uso real, o responsável troca a linha e pede a mudança.

| ID | Decisão | Padrão |
| --- | --- | --- |
| D1 | H (PR. UNIT.) | Calculado pela regra dos 10% ao ano; o valor informado pelo usuário prevalece |
| D2 | AB | Texto livre; indicador calculado fora do MVP |
| D3 | Arredondamento | Precisão total no banco; formato de 2 casas na exibição e na exportação |
| D4 | Coluna Q | Replicar o 7% fixo e registrar como suspeito |
| D5 | Palavra-chave de H | Replicar a busca que diferencia maiúsculas |
| D6 | Ano usado em H | Ano da data de referência da atualização |
| D7 | Fornecedor vazio ou inexistente | Células calculadas vazias; finalizar bloqueado |
| D8 | Aprovação e perfil Gerente | Sem aprovação; Gerente = Operador + vê e exporta tudo |
| D9 | Margem do fornecedor | Margem antiga × Fator Margem, com margem manual opcional |
| D10 | Ajuste Mossoró | Cadastrado, rotulado como não utilizado |
| D11 | Limite de linhas | Sem limite |

### 18. Regras finais

- Implemente o sistema; não entregue apenas um plano.
- Calcule só no backend e não altere regras comerciais.
- Mantenha H (custo unitário do fornecedor) e Z (preço de venda atual no ERP) separados.
- Entregue um ZIP com o projeto completo (código, banco inicializável por comando, script de importação, testes, requirements.txt, .env.example, README e docs), sem ambiente virtual, caches nem segredos.
- No relatório final, diga o que foi implementado, o que ficou pendente e quais decisões D1 a D11 foram aplicadas, com a saída real dos testes.
