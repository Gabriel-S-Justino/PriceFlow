"""Optional actual browser smoke test (CI installs Chromium)."""
import os
from threading import Thread

import pytest
from werkzeug.serving import make_server

from test_hardening import app, login, create, item  # noqa: F401

def test_browser_session_switch_and_creation(app):
    playwright=pytest.importorskip('playwright.sync_api')
    executable=os.environ.get('PLAYWRIGHT_EXECUTABLE')
    server=make_server('127.0.0.1',0,app,threaded=True)
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as pw:
            try:
                browser=pw.chromium.launch(headless=True,executable_path=executable,args=['--no-sandbox'])
            except playwright.Error as exc:
                if not executable and not os.environ.get('CI') and "Executable doesn't exist" in str(exc):
                    pytest.skip('Instale o Chromium do Playwright para executar o teste E2E.')
                raise
            try:
                page=browser.new_page()
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                def sign_in(name):
                    page.locator('#username').fill(name)
                    page.locator('#password').fill('test-password-not-real')
                    page.locator('#btn-login-submit').click()
                    playwright.expect(page.locator('#app')).to_be_visible()
                sign_in('operator')
                page.locator('#update-title').fill('Exclusive browser batch')
                page.locator('#update-refdate').fill('2026-12-17')
                page.locator('#create-update').click()
                playwright.expect(page.locator('#active-update-title')).to_have_text('Exclusive browser batch')
                page.locator('input[name=reference]').fill('BROWSER-REF')
                page.locator('select[name=supplier_id]').select_option('1')
                page.locator('input[name=input_h_manual]').fill('100')
                page.locator('input[name=input_z]').fill('150')
                page.locator('#item-edit-form button[type=submit]').click()
                playwright.expect(page.locator('#operational-table')).to_contain_text('BROWSER-REF')
                page.locator('#logout-btn').click()
                page.locator('#confirm-accept').click()
                playwright.expect(page.locator('#login')).to_be_visible()
                sign_in('outsider')
                playwright.expect(page.locator('#active-update-panel')).to_be_hidden()
                playwright.expect(page.locator('#updatelist')).not_to_contain_text('Exclusive browser batch')
                assert not errors,errors
            finally:
                browser.close()
    finally:
        server.shutdown();thread.join(timeout=5)
