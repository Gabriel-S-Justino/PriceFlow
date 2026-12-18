import os
import logging
from datetime import timedelta
from dotenv import load_dotenv
from flask import Flask, jsonify, request, render_template
from .db import init_app, get_db

def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)

    flask_env = os.environ.get('FLASK_ENV', 'production')
    is_prod = flask_env == 'production'

    app.config.from_mapping(
        SECRET_KEY=os.environ.get('SECRET_KEY'),
        DATABASE=os.environ.get('DATABASE', os.path.join(app.instance_path, 'priceflow.sqlite')),
        AUDIT_LOG_DIR=os.environ.get('AUDIT_LOG_DIR', os.path.join(os.path.dirname(app.root_path), 'logs')),
        SESSION_MINUTES=int(os.environ.get('SESSION_MINUTES', '60')),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.environ.get(
            'SESSION_COOKIE_SECURE', 'true' if is_prod else 'false'
        ).lower() in ('true', '1') or (is_prod and os.environ.get('FORCE_HTTPS') == '1'),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024  # 2 MB max request body
    )

    if test_config:
        app.config.update(test_config)

    if not app.testing and (not app.config.get('SECRET_KEY') or len(app.config['SECRET_KEY']) < 32 or app.config['SECRET_KEY'] == 'ponha_uma_chave_secreta_aqui'):
        raise RuntimeError('Configure SECRET_KEY no arquivo .env antes de iniciar.')

    if not 1 <= app.config['SESSION_MINUTES'] <= 1440:
        raise RuntimeError('SESSION_MINUTES deve estar entre 1 e 1440.')
    if is_prod and not app.testing and not app.config['SESSION_COOKIE_SECURE']:
        raise RuntimeError('Produção exige SESSION_COOKIE_SECURE=true. Para HTTP local use FLASK_ENV=development.')
    app.permanent_session_lifetime = timedelta(minutes=app.config['SESSION_MINUTES'])
    os.makedirs(app.instance_path, exist_ok=True)

    # Configuração de Logs
    logging.basicConfig(
        level=logging.INFO if is_prod else logging.DEBUG,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
    )

    init_app(app)

    from .routes.api import bp
    app.register_blueprint(bp)
    from .routes.auth import auth
    app.register_blueprint(auth)
    from .routes.pages import pages
    app.register_blueprint(pages)

    # Endpoint de Monitoramento / Healthcheck
    @app.get('/health')
    @app.get('/api/health')
    def healthcheck():
        try:
            db = get_db()
            db.execute('SELECT id FROM users LIMIT 1').fetchone()
            db.execute('SELECT id FROM global_settings LIMIT 1').fetchone()
            db.execute('SELECT version FROM schema_migrations LIMIT 1').fetchone()
            return jsonify(status='ok'), 200
        except Exception:
            app.logger.exception('Falha interna no health check')
            return jsonify(status='unhealthy'), 503

    # Headers de Segurança HTTP
    @app.after_request
    def security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy'] = 'geolocation=(), camera=(), microphone=()'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; form-action 'self'; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        )
        if request.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        if app.config.get('SESSION_COOKIE_SECURE'):
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        return response

    # Tratamento Global de Erros (Prevenção de Vazamento de Stack Traces)
    @app.errorhandler(404)
    def handle_not_found(e):
        if request.path.startswith('/api/'):
            return jsonify(error='Recurso não encontrado', status=404), 404
        return render_template('index.html'), 404

    @app.errorhandler(400)
    def handle_bad_request(e):
        if request.path.startswith('/api/'):
            return jsonify(error='Requisição inválida', status=400), 400
        return 'Requisição inválida', 400

    @app.errorhandler(413)
    def handle_request_too_large(e):
        if request.path.startswith('/api/'):
            return jsonify(error='Requisição excede o limite permitido.', status=413), 413
        return 'Requisição excede o limite permitido.', 413

    @app.errorhandler(500)
    def handle_server_error(e):
        app.logger.exception('Erro interno não tratado no servidor')
        if request.path.startswith('/api/'):
            return jsonify(error='Erro interno no servidor. Contate o administrador.', status=500), 500
        return 'Erro interno no servidor', 500

    from .cli import register
    register(app)
    return app
