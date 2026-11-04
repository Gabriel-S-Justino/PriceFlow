# Divergências e decisões de leitura

## Verificação do arquivo v3.2.2
- MODELO-V2: 33 colunas, cabeçalho na linha 7; fórmulas matriciais nas colunas calculadas e entradas fixas X/Y/Z em zero nas linhas-modelo.
- Tabela-V2: os dados ocupam linhas 2–135 (134 fornecedores); há linhas adicionais vazias até 139.
- Config: 14 parâmetros nas linhas 2–15.
- A fórmula de H usa `YEAR(TODAY())`; o PriceFlow substitui a referência dinâmica pelo ano congelado da atualização, conforme D6.
- Q utiliza 7% fixos; reproduzido e mantido como regra suspeita D4.
- A planilha usa IFERROR para retornar vazio em algumas colunas; a aplicação representa dependências inválidas como nulas quando o fornecedor está ausente.

## Limitações de confirmação
Não foi possível executar Microsoft Excel 365 nesta sessão. Portanto, nenhum caso será marcado como “confirmado no Excel”.
