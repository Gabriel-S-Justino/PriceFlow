import os
import sys
from app import create_app

# Selecionar o ambiente antes de validar a configuração da aplicação.
if __name__ == "__main__" and ("--dev" in sys.argv or os.environ.get("FLASK_DEBUG", "").lower() in ("true", "1")):
    os.environ["FLASK_ENV"] = "development"
    os.environ["SESSION_COOKIE_SECURE"] = "false"

app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', '5000'))
    debug = os.environ.get('FLASK_DEBUG', 'false').lower() in ('true', '1') or '--dev' in sys.argv
    host = '127.0.0.1' if debug else os.environ.get('HOST', '0.0.0.0')
    threads = int(os.environ.get('THREADS', '8'))

    if debug:
        app.config['SESSION_COOKIE_SECURE'] = False
        print(f"[*] PriceFlow ERP [DESENVOLVIMENTO] ativo.")
        print(f"[*] Escutando em: http://{host}:{port}")
        app.run(host=host, port=port, debug=True)
    else:
        try:
            from waitress import serve
            print(f"[+] PriceFlow ERP [PRODUÇÃO] iniciado via Waitress WSGI")
            print(f"[+] Escutando em: http://{host}:{port}")
            print(f"[+] Threads ativas: {threads}")
            serve(app, host=host, port=port, threads=threads)
        except ImportError as exc:
            raise RuntimeError(
                'Waitress não está instalado; instale as dependências do projeto.'
            ) from exc
