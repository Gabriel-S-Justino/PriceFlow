#!/bin/bash

# Execute na raiz do repositório. O Flask solicita as credenciais sem exibi-las.
set -e

echo ""
echo "================================"
echo "       CADASTRO DE USUARIO"
echo "================================"
echo "1 - Gerente"
echo "2 - Operador"
echo ""

read -rp "Selecione o perfil (1 ou 2): " choice

case "$choice" in
    1) role="gerente" ;;
    2) role="operador" ;;
    *)
        echo "Opcao invalida."
        exit 1
        ;;
esac

export FLASK_APP="${FLASK_APP:-run.py}"
python -m flask --app "$FLASK_APP" create-user --role "$role"
