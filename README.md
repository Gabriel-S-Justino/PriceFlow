# PriceFlow

Aplicação web interna para atualização e revisão de preços, baseada na planilha **PLANILHA DE CÁLCULOS AUTOMÁTICA — v3.2.2**. O sistema mantém fornecedores e parâmetros globais, calcula os preços sugeridos, organiza o trabalho em lotes e registra operações em auditoria.

## Funcionalidades

- Login com perfis de administrador, gerente e operador.
- Lotes nos estados **Rascunho**, **Em Análise** e **Finalizado**. Um lote novo sempre começa como rascunho.
- Revisão por etapa: operadores trabalham em seus rascunhos; gerentes revisam lotes em análise e podem alterar anotações e os campos de preço permitido; administradores gerenciam usuários, fornecedores, parâmetros e lotes.
- Cálculo dos preços conforme os parâmetros comerciais e fiscais cadastrados, com exportação do lote para Excel.
- Painel com lotes e fornecedores, tema claro/escuro, sidebar recolhível e visualização do perfil.
- Auditoria legível em arquivos organizados por ano, mês e dia, além dos registros de auditoria mantidos no banco.

## Requisitos

- Python 3.11 ou superior.
- Dependências listadas em `requirements.txt`.
- Para produção, uma planilha de origem própria (não versionada). Para demonstração, use `tests/fixtures/demo.xlsx`, exclusivamente fictícia.

## Instalação

Na raiz do repositório, crie e ative um ambiente virtual:

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Instale os pacotes e prepare a configuração local:

```bash
python -m pip install -r requirements.txt
```

Copie `.env.example` para `.env` e defina uma chave secreta exclusiva. Por exemplo, gere-a com:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Coloque o resultado em `SECRET_KEY` no arquivo `.env`. Não compartilhe nem versione esse arquivo.

### Configurações

| Variável | Padrão do projeto | Uso |
|---|---|---|
| `SECRET_KEY` | Sem padrão seguro | Chave de assinatura das sessões; obrigatória ao iniciar a aplicação fora do modo de testes. |
| `DATABASE` | `instance/priceflow.sqlite` | Caminho do banco SQLite. |
| `SESSION_MINUTES` | `60` | Duração da sessão em minutos. |
| `HOST` | `0.0.0.0` | Interface de rede de escuta do servidor. |
| `PORT` | `5000` | Porta do servidor. |
| `THREADS` | `8` | Número de threads do Waitress quando iniciado por `run.py`. |
| `FLASK_ENV` | `production` no exemplo | Ambiente indicado pela configuração de exemplo. |
| `SESSION_COOKIE_SECURE` | `true` no exemplo | Mantenha `true` em produção quando o acesso ocorrer por HTTPS. |
| `FORCE_HTTPS` | Não definido | Com `1`, também habilita o atributo Secure do cookie em produção atrás de HTTPS. |
| `AUDIT_LOG_DIR` | `logs/` no projeto | Diretório dos arquivos de auditoria. |

O arquivo `.env.example` é a referência dos valores iniciais. A chave deve ter pelo menos 32 caracteres. O cookie Secure é obrigatório em produção; o comando de desenvolvimento desabilita esse atributo e escuta apenas em `127.0.0.1`. Em produção, termine HTTPS em um proxy reverso confiável e mantenha o cookie Secure habilitado. Ajuste `DATABASE` e `AUDIT_LOG_DIR` para caminhos persistentes e com acesso restrito quando necessário.

## Inicialização

### Carga inicial dos dados

Para um banco novo, importe fornecedores e parâmetros da planilha:

```bash
python -m scripts.import_excel tests/fixtures/demo.xlsx
# Em produção, substitua pelo caminho da planilha autorizada.
```

O script espera as abas `Tabela-V2` e `Config`. Valida os dados, insere ou atualiza fornecedores e parâmetros de forma transacional e imprime um resumo JSON. Entradas inválidas abortam a carga, sem alteração parcial. A importação atualiza valores vindos da planilha; antes de repeti-la em uma base já em uso, confirme que o arquivo contém os dados que devem prevalecer.

### Criar usuários

Crie o primeiro administrador pelo terminal; o comando solicita nome, usuário e senha interativamente. A senha deve ter pelo menos 10 caracteres.

```bash
flask --app run.py create-admin
```

Administradores podem cadastrar usuários pela interface. Também é possível criar gerente ou operador pelo terminal:

```bash
flask --app run.py create-user --role gerente
flask --app run.py create-user --role operador
```

### Executar

Para desenvolvimento local:

```bash
python run.py --dev
```

Para execução com Waitress:

```bash
waitress-serve --listen=0.0.0.0:5000 run:app
```

Ou use `python run.py` para iniciar pelo `HOST`, `PORT` e `THREADS` definidos no ambiente. Em produção, acesse o endereço HTTPS configurado no proxy.

O comando Waitress escuta em todas as interfaces quando configurado com `0.0.0.0`. Use-o atrás de HTTPS e restrinja o acesso por firewall à rede interna autorizada; não exponha a aplicação diretamente à internet.

## Uso e permissões

| Perfil | Permissões principais |
|---|---|
| Operador | Cria e edita os próprios lotes enquanto estão em rascunho e os envia para análise. |
| Gerente | Visualiza lotes em análise, edita neles anotações, sugerido atacado, preço B atacado, sugerido matriz, preço B matriz e preço Recife; pode finalizar lotes. |
| Administrador | Gerencia usuários, fornecedores e parâmetros globais; pode editar e administrar lotes em qualquer etapa. |

Gerentes não criam lotes: revisam os existentes. Lotes finalizados são imutáveis, inclusive para administradores. Administradores e operadores autorizados podem criar revisões vinculadas ao original. O sistema aplica as permissões também nas rotas da API. Os parâmetros globais e os dados do fornecedor usados no cálculo ficam congelados no lote/linha, de forma consistente com o Excel.

Os parâmetros globais seguem os valores da planilha: percentuais são apresentados como porcentagem; fatores e valores unitários mantêm sua representação numérica. A lógica detalhada das fórmulas está em [`docs/spec_formulas.md`](docs/spec_formulas.md).

## Banco de dados e manutenção

O banco padrão é SQLite em `instance/priceflow.sqlite`; o diretório e o esquema são preparados pela aplicação. A inicialização aplica a migração versionada de `app/db.py` e verifica as chaves estrangeiras. Faça backup antes de atualizar um banco legado. Consulte [`database/README.md`](database/README.md) antes de alterar ou reverter o esquema.

Verifique as tabelas e contagens:

```bash
flask --app run.py check-integrity
```

Faça uma cópia consistente do banco enquanto a aplicação está em uso:

```bash
flask --app run.py backup "backups/priceflow.sqlite"
```

Crie o diretório de destino antes do backup, mantenha cópias fora do diretório da aplicação e teste periodicamente a restauração em uma cópia isolada. Para preservar a trilha de auditoria, inclua também o diretório `logs/` no processo de backup.

## Logs e auditoria

Os arquivos são organizados como `logs/AAAA/Mês/DD.log`, usando o horário local de Fortaleza. Os registros descrevem usuário ou processo, ação, entidade afetada e, quando aplicável, valores anteriores e novos. Eventos ficam no banco na mesma transação da alteração; `flask --app run.py flush-audit` reprocessa entregas pendentes em arquivo. A aplicação também mantém registros de auditoria no SQLite. Consulte [`logs/README.md`](logs/README.md) para detalhes e cuidados com dados sensíveis.

## Testes

Com o ambiente virtual ativo, execute:

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m coverage run --source=app,scripts -m pytest -q
python -m coverage report --fail-under=78
python -m pip_audit -r requirements.txt --no-deps --disable-pip
```

## Estrutura do repositório

```text
app/                    Aplicação Flask, rotas, serviços e interface estática
database/migrations/    Migrações SQL versionadas
docs/                   Fórmulas, equivalência e decisões da planilha
instance/               Banco SQLite local (não versionar dados operacionais)
logs/                   Arquivos de auditoria organizados por data
scripts/import_excel.py Importação inicial/atualização da planilha
source/                 Modelo vazio de exportação
tests/fixtures/         Planilha fictícia de demonstração
tests/                  Testes automatizados
run.py                  Ponto de entrada da aplicação
```

## Documentação relacionada

- [Fórmulas da planilha](docs/spec_formulas.md)
- [Equivalência dos cálculos](docs/equivalencia.md)
- [Divergências e decisões de leitura](docs/divergencias.md)
- [Banco de dados e migrações](database/README.md)
- [Relatório de melhorias e homologação](docs/hardening.md)
- [Logs e auditoria](logs/README.md)
- [Controles de segurança e configuração de produção](docs/security.md)

## Operação segura

- Use senhas individuais e não compartilhe contas.
- Restrinja a rede e as permissões de leitura do banco, dos backups e dos logs.
- Não versione `.env`, bancos operacionais ou cópias de segurança.
- Use HTTPS e cookie Secure em ambientes acessados por rede.
- Faça backup do banco e dos logs em uma rotina definida pela operação.
- Revise [docs/security.md](docs/security.md) antes de publicar uma instância ou configurar um proxy.
