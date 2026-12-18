/**
 * PriceFlow ERP - Módulo Principal Frontend
 * Sistema Enterprise de Formação e Gestão de Preços
 */

let token = null;
let currentUser = null;
let activeUpdate = null;
let activeUpdateData = null;
let suppliers = [];
let currentRows = [];
let showDetailedColumns = false;
let adminTab = 'users';
let confirmationResolver = null;
let sessionGeneration = 0;
let openUpdateSequence = 0;
let saveInProgress = false;

// Auxiliar de seleção DOM
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => document.querySelectorAll(selector);

// Configuração das Páginas e Módulos
const pageConfig = {
  prices: {
    title: 'Tabela de Preços & Dashboard',
    description: 'Gestão de atualizações de preços, cálculos de margem e memória fiscal.',
    breadcrumb: 'Tabela de Preços'
  },
  suppliers: {
    title: 'Cadastro de Fornecedores',
    description: 'Consulta e gestão comercial de fornecedores, alíquotas e margens.',
    breadcrumb: 'Fornecedores'
  },
  settings: {
    title: 'Parâmetros Globais',
    description: 'Constantes fiscais e comerciais utilizadas pelo motor de precificação.',
    breadcrumb: 'Parâmetros Globais'
  },
  admin: { title: 'Administração', description: 'Usuários, fornecedores e parâmetros globais.', breadcrumb: 'Admin' }
};

/* ==========================================================================
   Sistema de Notificações Corporativas (Toasts)
   ========================================================================== */

function showToast(message, type = 'info') {
  const container = $('#toast-container');
  if (!container) return;

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;

  const iconMap = {
    success: `<svg class="toast-icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>`,
    error: `<svg class="toast-icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg>`,
    warning: `<svg class="toast-icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>`,
    info: `<svg class="toast-icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>`
  };

  toast.innerHTML = `
    ${iconMap[type] || iconMap.info}
    <span>${escapeHtml(message)}</span>
  `;

  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(0.5rem)';
    setTimeout(() => toast.remove(), 250);
  }, 4000);
}

/* ==========================================================================
   Modal Genérico ERP
   ========================================================================== */

function openModal(title, bodyHtml, footerHtml) {
  const modal = $('#erp-modal');
  if (!modal) return;

  $('#modal-title').textContent = title;
  $('#modal-body').innerHTML = bodyHtml;
  $('#modal-footer').innerHTML = footerHtml;
  modal.hidden = false;
  modal.dataset.focusReturn = document.activeElement?.id || '';
  modal.querySelector('input, select, button')?.focus();
}

function closeModal() {
  const modal = $('#erp-modal');
  if (modal) {
    modal.hidden = true;
    if (modal.dataset.focusReturn) document.getElementById(modal.dataset.focusReturn)?.focus();
  }
  if (confirmationResolver) {
    const resolve = confirmationResolver;
    confirmationResolver = null;
    resolve(false);
  }
}

function confirmAction(title, message, confirmText = 'Confirmar', isDanger = false) {
  return new Promise(resolve => {
    if (confirmationResolver) closeModal();
    confirmationResolver = resolve;
    openModal(
      title,
      `<p>${escapeHtml(message)}</p>`,
      `<button type="button" class="btn btn-secondary" id="confirm-cancel">Cancelar</button><button type="button" class="btn ${isDanger ? 'btn-danger' : 'btn-primary'}" id="confirm-accept">${escapeHtml(confirmText)}</button>`
    );

    const finish = value => {
      const pending = confirmationResolver;
      confirmationResolver = null;
      const modal = $('#erp-modal');
      if (modal) modal.hidden = true;
      pending?.(value);
    };
    $('#confirm-cancel')?.addEventListener('click', () => finish(false));
    $('#confirm-accept')?.addEventListener('click', () => finish(true));
    $('#confirm-accept')?.focus();
  });
}

/* ==========================================================================
   Comunicação com a API REST
   ========================================================================== */

async function api(url, opts = {}) {
  const generation = sessionGeneration;
  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { 'X-CSRFToken': token } : {}),
    ...(opts.headers || {})
  };

  const response = await fetch('/api' + url, {
    ...opts,
    headers
  });

  const data = await response.json().catch(() => ({}));
  if (generation !== sessionGeneration) throw new Error('Sessão alterada. Solicitação anterior descartada.');

  if (!response.ok) {
    if (response.status === 401 && !url.includes('/login') && !url.includes('/me')) {
      handleUnauthorized();
    }
    throw new Error(data.error || response.statusText || 'Erro na requisição');
  }

  return data;
}

function handleUnauthorized() {
  sessionGeneration++;
  openUpdateSequence++;
  token = null;
  currentUser = null;
  activeUpdate = null;
  activeUpdateData = null;
  currentRows = [];
  suppliers = [];
  for (const selector of ['#updatelist','#operational-table','#itemform','#admin-content','#supplierlist','#settingslist','#stats','#update-actions']) {
    const node = $(selector);
    if (node) node.replaceChildren();
  }
  if ($('#active-update-panel')) $('#active-update-panel').hidden = true;
  closeModal();
  document.body.classList.add('is-logged-out');
  $('#login').hidden = false;
  $('#app').hidden = true;
  $('#user-profile-badge').hidden = true;
  $('#auth-status-logged-out').hidden = false;
  if ($('#admin-nav-link')) $('#admin-nav-link').hidden = true;
}

/* ==========================================================================
   Formatação e Sanitização
   ========================================================================== */

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#039;'
  })[char]);
}

function formatValue(value) {
  if (value === null || value === undefined || value === '') return '—';

  const number = Number(value);
  if (!Number.isNaN(number)) {
    return number.toLocaleString('pt-BR', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2
    });
  }

  return String(value);
}

const percentageSettingKeys = new Set([
  'acrescimo_matriz', 'acrescimo_preco_b',
  'icms_atacado_nacional', 'icms_atacado_importado',
  'icms_mb_nacional', 'icms_mb_importado', 'icms_recife',
  'credito_nacional', 'credito_importado', 'ajuste_mossoro'
]);

function formatSettingValue(setting) {
  const number = Number(setting.value);
  if (!Number.isFinite(number)) return String(setting.value ?? '—');
  if (percentageSettingKeys.has(setting.key)) {
    return `${(number * 100).toLocaleString('pt-BR', {
      minimumFractionDigits: setting.key === 'icms_recife' ? 2 : 0,
      maximumFractionDigits: 2
    })}%`;
  }
  return number.toLocaleString('pt-BR', { maximumFractionDigits: 4 });
}

// Shift a decimal point without rounding through IEEE-754.
function shiftDecimal(value, places) {
  const match = /^([+-]?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(String(value));
  if (!match || !(match[2] || match[3])) return '';
  const exponent = Number(match[4] || 0) + places;
  if (!Number.isInteger(exponent) || Math.abs(exponent) > 150) return '';
  const digits = match[2] + (match[3] || '');
  const position = match[2].length + exponent;
  const decimal = position <= 0 ? '0.' + '0'.repeat(-position) + digits :
    position >= digits.length ? digits + '0'.repeat(position - digits.length) :
    digits.slice(0, position) + '.' + digits.slice(position);
  return (match[1] === '-' ? '-' : '') + decimal.replace(/^0+(?=\d)/, '');
}

function settingInputValue(setting) {
  return shiftDecimal(setting.value, percentageSettingKeys.has(setting.key) ? 2 : 0);
}

function formatDateBR(dateStr) {
  if (!dateStr) return '—';
  try {
    const parts = dateStr.split('-');
    if (parts.length === 3) {
      return `${parts[2]}/${parts[1]}/${parts[0]}`;
    }
    return dateStr;
  } catch {
    return dateStr;
  }
}

function getInitials(name) {
  if (!name) return 'PF';
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

/* ==========================================================================
   Navegação e Controle de Telas
   ========================================================================== */

function showPage(page, updateHash = true) {
  const selected = page === 'admin' && currentUser?.role !== 'administrador'
    ? 'prices'
    : (pageConfig[page] ? page : 'prices');

  $$('.page-content').forEach(section => {
    section.hidden = section.id !== `page-${selected}`;
  });

  $$('#main-nav a[data-page]').forEach(link => {
    const active = link.dataset.page === selected;
    link.classList.toggle('active', active);
    if (active) {
      link.setAttribute('aria-current', 'page');
    } else {
      link.removeAttribute('aria-current');
    }
  });

  const conf = pageConfig[selected];
  if ($('#page-title')) $('#page-title').textContent = conf.title;
  if ($('#page-description')) $('#page-description').textContent = conf.description;
  if ($('#breadcrumb-current')) $('#breadcrumb-current').textContent = conf.breadcrumb;

  if (updateHash && window.location.hash !== `#${selected}`) {
    window.history.replaceState(null, '', `#${selected}`);
  }

  // Fecha sidebar móvel ao navegar
  closeSidebar();
  if (selected === 'admin') loadAdminTab(adminTab);
}

function openSidebar() {
  const sidebar = $('#sidebar');
  const backdrop = $('#sidebar-backdrop');
  if (sidebar) sidebar.classList.add('sidebar-open');
  if (backdrop) backdrop.classList.add('active');
}

function closeSidebar() {
  const sidebar = $('#sidebar');
  const backdrop = $('#sidebar-backdrop');
  if (sidebar) sidebar.classList.remove('sidebar-open');
  if (backdrop) backdrop.classList.remove('active');
}

/* ==========================================================================
   Autenticação & Sessão
   ========================================================================== */

async function checkSession() {
  try {
    const user = await api('/me');
    if (user && user.id) {
      token = user.csrf_token;
      currentUser = user;
      setupAuthenticatedState(user);
      await refresh();
      return true;
    }
  } catch {
    handleUnauthorized();
  }
  return false;
}

function setupAuthenticatedState(user) {
  document.body.classList.remove('is-logged-out');
  $('#login').hidden = true;
  $('#app').hidden = false;
  $('#user-profile-badge').hidden = false;
  $('#auth-status-logged-out').hidden = true;

  if ($('#who')) $('#who').textContent = user.name || user.username;
  if ($('#user-avatar')) $('#user-avatar').textContent = getInitials(user.name || user.username);
  if ($('#user-role-badge')) $('#user-role-badge').textContent = ({administrador:'Administrador',operador:'Operador',gerente:'Gerente'})[user.role] || user.role;
  if ($('#admin-nav-link')) $('#admin-nav-link').hidden = user.role !== 'administrador';
  if ($('.create-update-box')) $('.create-update-box').hidden = !['administrador','operador'].includes(user.role);

  showPage(window.location.hash.slice(1) || 'prices');
}

async function login(event) {
  if (event) event.preventDefault();

  const msgEl = $('#loginmsg');
  const submitBtn = $('#btn-login-submit');

  const usernameInput = $('#username');
  const passwordInput = $('#password');

  const username = usernameInput.value.trim();
  const password = passwordInput.value;

  if (!username || !password) {
    if (msgEl) {
      msgEl.textContent = 'Informe usuário e senha para continuar.';
      msgEl.hidden = false;
    }
    return;
  }

  try {
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.querySelector('.btn-text').textContent = 'Autenticando...';
    }

    const result = await api('/login', {
      method: 'POST',
      body: JSON.stringify({ username, password })
    });

    token = result.csrf_token;
    currentUser = result;

    if (msgEl) msgEl.hidden = true;
    usernameInput.value = '';
    passwordInput.value = '';

    setupAuthenticatedState(result);
    showToast(`Bem-vindo, ${result.name}!`, 'success');
    await refresh();
  } catch (error) {
    if (msgEl) {
      msgEl.textContent = error.message;
      msgEl.hidden = false;
    }
    showToast(error.message, 'error');
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.querySelector('.btn-text').textContent = 'Entrar no Sistema';
    }
  }
}

async function logout() {
  if (!await confirmAction('Encerrar sessão', 'Deseja realmente encerrar sua sessão?', 'Encerrar')) return;

  try {
    await api('/logout', { method: 'POST' });
  } catch (error) {
    showToast('Não foi possível confirmar o encerramento da sessão. Tente novamente.', 'error');
    return;
  }

  handleUnauthorized();
  showToast('Sessão encerrada com sucesso.', 'info');
}

/* ==========================================================================
   Recarregamento de Dados Globais
   ========================================================================== */

async function refresh() {
  try {
    await Promise.all([
      loadDashboard(),
      loadUpdates(),
      loadSuppliers(),
      loadSettings()
    ]);
  } catch (error) {
    console.error('Erro ao atualizar dados:', error);
  }
}

function applyTheme(theme) {
  const selected = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = selected;
  const button = $('#theme-toggle');
  if (button) {
    const activateTheme = selected === 'dark' ? 'Ativar tema claro' : 'Ativar tema escuro';
    button.setAttribute('aria-label', activateTheme);
    button.title = activateTheme;
    button.innerHTML = selected === 'dark'
      ? '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"></path></svg>'
      : '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z"></path></svg>';
  }
  localStorage.setItem('priceflow-theme', selected);
}

function openProfile() {
  if (!currentUser) return;
  const roles = {administrador:'Administrador',operador:'Operador',gerente:'Gerente'};
  openModal('Meu perfil', `<dl class="profile-details"><dt>Nome</dt><dd>${escapeHtml(currentUser.name)}</dd><dt>Usuário</dt><dd>${escapeHtml(currentUser.username)}</dd><dt>Perfil</dt><dd>${escapeHtml(roles[currentUser.role] || currentUser.role)}</dd><dt>ID</dt><dd>${escapeHtml(currentUser.id)}</dd><dt>Criado em</dt><dd>${escapeHtml(currentUser.created_at || '—')}</dd></dl>`, '<button type="button" class="btn btn-primary" id="modal-close-profile">Fechar</button>');
  $('#modal-close-profile')?.addEventListener('click', closeModal);
}

/* ==========================================================================
   Dashboard KPIs
   ========================================================================== */

async function loadDashboard() {
  try {
    const data = await api('/dashboard');
    const statsContainer = $('#stats');
    if (!statsContainer) return;

    const suppliersCount = data.active_suppliers ?? data.suppliers ?? 0;
    const draftsCount = data.drafts ?? 0;
    const finalizedCount = data.finalized ?? 0;
    const inReviewCount = data.in_review ?? 0;
    const itemsCount = data.products ?? data.items ?? 0;

    statsContainer.innerHTML = `
      <div class="stat-card">
        <div class="stat-card-content">
          <span class="stat-card-title">Fornecedores Ativos</span>
          <strong class="stat-card-value">${suppliersCount}</strong>
          <span class="stat-card-badge">Base cadastrada ativa</span>
        </div>
        <div class="stat-card-icon blue">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/>
            <circle cx="12" cy="7" r="4"/>
          </svg>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-card-content">
          <span class="stat-card-title">Lotes em Rascunho</span>
          <strong class="stat-card-value">${draftsCount}</strong>
          <span class="stat-card-badge">Em edição aberta</span>
        </div>
        <div class="stat-card-icon amber">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M12 20h9"></path>
            <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path>
          </svg>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-card-content">
          <span class="stat-card-title">Lotes Finalizados</span>
          <strong class="stat-card-value">${finalizedCount}</strong>
          <span class="stat-card-badge">Congelados / Vigentes</span>
        </div>
        <div class="stat-card-icon green">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path>
            <polyline points="22 4 12 14.01 9 11.01"></polyline>
          </svg>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-card-content">
          <span class="stat-card-title">Lotes em Análise</span>
          <strong class="stat-card-value">${inReviewCount}</strong>
          <span class="stat-card-badge">Aguardando revisão</span>
        </div>
        <div class="stat-card-icon amber"><span aria-hidden="true">◷</span></div>
      </div>

      <div class="stat-card">
        <div class="stat-card-content">
          <span class="stat-card-title">Total de Itens</span>
          <strong class="stat-card-value">${itemsCount}</strong>
          <span class="stat-card-badge">Produtos precificados</span>
        </div>
        <div class="stat-card-icon purple">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path>
          </svg>
        </div>
      </div>
    `;
  } catch (error) {
    console.error('Erro ao carregar métricas:', error);
  }
}

/* ==========================================================================
   Gestão de Atualizações de Preço
   ========================================================================== */

async function loadUpdates() {
  const container = $('#updatelist');
  const countBadge = $('#update-count-badge');
  if (!container) return;

  try {
    const updates = await api('/updates');

    if (countBadge) {
      countBadge.textContent = `${updates.length} lote(s)`;
    }

    if (!updates || updates.length === 0) {
      container.innerHTML = `
        <div class="empty-state span-all">
          <p>Nenhuma atualização cadastrada. Utilize o formulário acima para iniciar.</p>
        </div>
      `;
      return;
    }

    container.innerHTML = updates.map(update => {
      const statusNames = {rascunho:'Rascunho',em_analise:'Em Análise',finalizado:'Finalizado'};
      const statusBadge = `<span class="badge ${update.status === 'finalizado' ? 'badge-success' : update.status === 'em_analise' ? 'badge-info' : 'badge-warning'}">${statusNames[update.status] || 'Rascunho'}</span>`;
      
      const isActive = activeUpdate && String(activeUpdate) === String(update.id);
      const canDelete = update.status !== 'finalizado' && (currentUser.role === 'administrador' ||
        (currentUser.role === 'operador' && update.status === 'rascunho' && update.created_by === currentUser.id));

      return `
        <div class="update-card ${isActive ? 'active-card' : ''}" data-update-id="${update.id}">
          <div class="update-card-header">
            <h4 class="update-card-title">${escapeHtml(update.title)}</h4>
            ${statusBadge}
          </div>
          <div class="update-card-meta">
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
              <rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect>
              <line x1="16" y1="2" x2="16" y2="6"></line>
              <line x1="8" y1="2" x2="8" y2="6"></line>
              <line x1="3" y1="10" x2="21" y2="10"></line>
            </svg>
            <span>Ref: ${formatDateBR(update.reference_date)}</span>
          </div>
          <div class="update-card-footer">
            <span class="badge badge-neutral">ID #${update.id}</span>
            <div class="card-footer-actions">
              ${canDelete ? `<button type="button" class="btn btn-ghost btn-sm" data-delete-update="${update.id}" title="Excluir Lote" aria-label="Excluir lote">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
                  <polyline points="3 6 5 6 21 6"></polyline>
                  <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                </svg>
              </button>` : ''}
              <button type="button" class="btn btn-secondary btn-sm" data-open-update="${update.id}">
                <span>${isActive ? 'Visualizando' : 'Abrir Lote'}</span>
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
                  <polyline points="9 18 15 12 9 6"></polyline>
                </svg>
              </button>
            </div>
          </div>
        </div>
      `;
    }).join('');

    container.querySelectorAll('[data-open-update]').forEach(button => {
      button.addEventListener('click', () => {
        openUpdate(button.dataset.openUpdate);
      });
    });

    container.querySelectorAll('[data-delete-update]').forEach(button => {
      button.addEventListener('click', (event) => {
        event.stopPropagation();
        deleteUpdate(button.dataset.deleteUpdate);
      });
    });
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function createUpdate(event) {
  if (event) event.preventDefault();

  const titleInput = $('#update-title') || $('#title');
  const refdateInput = $('#update-refdate') || $('#refdate');

  const title = (titleInput?.value || '').trim();
  const reference_date = refdateInput?.value;

  if (!title || !reference_date) {
    showToast('Informe o título e a data de referência.', 'warning');
    return;
  }

  try {
    const result = await api('/updates', {
      method: 'POST',
      body: JSON.stringify({ title, reference_date })
    });

    if (titleInput) titleInput.value = '';
    if (refdateInput) refdateInput.value = '';

    showToast('Atualização de preços criada com sucesso!', 'success');
    await refresh();
    await openUpdate(result.id);
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function deleteUpdate(updateId) {
  try {
    const allUpdates = await api('/updates');
    const update = allUpdates.find(u => String(u.id) === String(updateId));
    const title = update ? `"${update.title}"` : 'este lote';

    if (!await confirmAction('Excluir lote', `Tem certeza que deseja excluir o lote de precificação ${title}? Esta ação removerá o lote e seus itens.`, 'Excluir lote', true)) {
      return;
    }

    await api(`/updates/${updateId}`, { method: 'DELETE' });
    showToast('Lote de precificação excluído com sucesso!', 'success');

    if (activeUpdate && String(activeUpdate) === String(updateId)) {
      activeUpdate = null;
      activeUpdateData = null;
      currentRows = [];
      const panel = $('#active-update-panel');
      if (panel) panel.hidden = true;
    }

    await refresh();
  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ==========================================================================
   Atualização Ativa e Visualização de Itens
   ========================================================================== */

async function openUpdate(id) {
  try {
    const seq = ++openUpdateSequence;
    const [result, details] = await Promise.all([
      api(`/updates/${id}/items`), api(`/updates/${id}`)
    ]);
    if (seq !== openUpdateSequence || !currentUser) return;
    activeUpdate = id;
    currentRows = Array.isArray(result) ? result : (result.items || []);
    activeUpdateData = details;

    // Exibe o painel de atualização ativa
    const panel = $('#active-update-panel');
    if (panel) panel.hidden = false;

    // Atualiza cabeçalho do painel
    if ($('#active-update-title') && activeUpdateData) {
      $('#active-update-title').textContent = activeUpdateData.title;
    }
    if ($('#active-update-date') && activeUpdateData) {
      $('#active-update-date').textContent = `Data de Referência: ${formatDateBR(activeUpdateData.reference_date)}`;
    }
    if ($('#active-update-status') && activeUpdateData) {
      const status = activeUpdateData.status;
      $('#active-update-status').className = status === 'finalizado' ? 'badge badge-success' : status === 'em_analise' ? 'badge badge-info' : 'badge badge-warning';
      $('#active-update-status').textContent = ({rascunho:'Rascunho',em_analise:'Em Análise',finalizado:'Finalizado'})[status] || status;
    }

    // Configura botões de Ação do Lote
    const actionsContainer = $('#update-actions');
    if (actionsContainer && activeUpdateData) {
      const status = activeUpdateData.status;
      const isFinalized = status === 'finalizado';
      const canSubmit = status === 'rascunho' && (currentUser.role === 'administrador' || (currentUser.role === 'operador' && activeUpdateData.created_by === currentUser.id));
      const canFinalize = status === 'em_analise' && ['administrador','gerente'].includes(currentUser.role);

      actionsContainer.innerHTML = `
        <a href="/api/updates/${id}/export" class="btn btn-secondary">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
            <polyline points="7 10 12 15 17 10"></polyline>
            <line x1="12" y1="15" x2="12" y2="3"></line>
          </svg>
          <span>Exportar Planilha Excel</span>
        </a>
        ${isFinalized && ['administrador','operador'].includes(currentUser.role) ? '<button type="button" id="revision-update" class="btn btn-secondary">Criar revisão</button>' : ''}
        ${canSubmit || canFinalize ? `
          <button type="button" id="finalize-update" class="btn btn-primary">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
              <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
            </svg>
            <span>${canSubmit ? 'Enviar para análise' : 'Finalizar'}</span>
          </button>
        ` : ''}
        ${!isFinalized && (currentUser.role === 'administrador' || (status === 'rascunho' && currentUser.role === 'operador' && activeUpdateData.created_by === currentUser.id)) ? `<button type="button" id="delete-current-update" class="btn btn-ghost btn-danger-action" title="Excluir este lote de precificação">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="3 6 5 6 21 6"></polyline>
            <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
          </svg>
          <span>Excluir Lote</span>
        </button>` : ''}
      `;

      $('#revision-update')?.addEventListener('click', async () => {
        if (!await confirmAction('Criar revisão','Criar um novo rascunho sem modificar o lote finalizado?','Criar revisão')) return;
        try { const result = await api(`/updates/${id}/revision`, {method:'POST'}); await refresh(); await openUpdate(result.id); }
        catch(error) { showToast(error.message,'error'); }
      });
      $('#delete-current-update')?.addEventListener('click', () => {
        deleteUpdate(id);
      });

      const finalizeBtn = $('#finalize-update');
      if (finalizeBtn) {
        finalizeBtn.addEventListener('click', async () => {
          if (!await confirmAction(
            canSubmit ? 'Enviar lote para análise' : 'Finalizar lote',
            canSubmit ? 'Confirma o envio deste lote para análise?' : 'Confirma a finalização deste lote?',
            canSubmit ? 'Enviar para análise' : 'Finalizar'
          )) {
            return;
          }

          try {
            await api(`/updates/${id}/${canSubmit ? 'submit' : 'finalize'}`, { method: 'POST' });
            showToast(canSubmit ? 'Lote enviado para análise.' : 'Lote finalizado.', 'success');
            await refresh();
            await openUpdate(id);
          } catch (error) {
            showToast(error.message, 'error');
          }
        });
      }
    }

    // Inicializa a linha linear estilo planilha se rascunho
    const canCreateItems = activeUpdateData?.status === 'rascunho' && (currentUser.role === 'administrador' || (currentUser.role === 'operador' && activeUpdateData.created_by === currentUser.id));
    const canAdminEditAnalysis = activeUpdateData?.status === 'em_analise' && currentUser.role === 'administrador';
    const entryPanel = $('#item-entry');
    if (!canCreateItems && !canAdminEditAnalysis) {
      if (entryPanel) entryPanel.hidden = true;
    } else {
      if (entryPanel) entryPanel.hidden = false;
      if (canCreateItems) renderItemForm();
      else $('#itemform').innerHTML = '<p class="section-subtitle">Selecione uma linha para editar os dados do lote em análise.</p>';
    }

    // Renderiza a tabela operacional com os itens
    renderOperationalTable(currentRows);

    // Rola suavemente até o lote selecionado
    panel?.scrollIntoView({ behavior: 'smooth', block: 'start' });

    // Atualiza classes ativas nos cards
    $$('.update-card').forEach(card => {
      card.classList.toggle('active-card', String(card.dataset.updateId) === String(id));
    });

  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ==========================================================================
   Tabela Operacional de Cálculos
   ========================================================================== */

function getCalculatedValues(item) {
  return item.calculated_values || item.values || item.calculated || {};
}

function getOperationalValue(item, key) {
  const values = getCalculatedValues(item);

  if (key === 'Z') {
    return item.input_z ?? values.Z ?? values.input_z ?? '';
  }

  if (key === 'H_efetivo') {
    return values.H_efetivo ??
      values.H?.effective ??
      values.H ??
      item.input_h_manual ??
      '';
  }

  if (key === 'AA_efetivo') {
    return values.AA_efetivo ??
      values.AA?.effective ??
      values.AA ??
      item.input_aa_manual ??
      '';
  }

  if (key === 'C') {
    if (item.supplier_origin) return item.supplier_origin;
    if (item.origin) return item.origin;

    try {
      const snapshot = typeof item.supplier_snapshot === 'string'
        ? JSON.parse(item.supplier_snapshot)
        : item.supplier_snapshot;

      return snapshot?.origin ?? '';
    } catch {
      return '';
    }
  }

  if (key === 'input_x') return item.input_x ?? '0';
  if (key === 'input_y') return item.input_y ?? '0';

  const calculated = values[key];
  if (calculated && typeof calculated === 'object') {
    return calculated.effective ?? calculated.calculated ?? '';
  }

  if (calculated !== undefined && calculated !== null) {
    return calculated;
  }

  return item[key] ?? '';
}

const operationalColumns = [
  ['position', 'Nº', false],
  ['reference', 'Referência', false],
  ['C', 'Origem', true],
  ['supplier_name', 'Fornecedor', false],
  ['input_year', 'Ano Entrada', false],
  ['input_obs', 'OBS', false],
  ['input_old_cost', 'Custo Antigo', false],
  ['H_efetivo', 'PR. Unitário', false],
  ['I', 'IPI (%)', false],
  ['J', 'VR. IPI', true],
  ['K', 'Custo Fábrica', true],
  ['L', 'Frete/Desc (%)', true],
  ['M', 'Simples (%)', true],
  ['N', 'ST Atacado', true],
  ['O', 'ST M/B', true],
  ['P', 'ST Recife', true],
  ['Q', 'ST Mossoró', true],
  ['R', 'Aquis. Atacado', true],
  ['S', 'Aquis. M/B', true],
  ['T', 'Aquis. Mossoró', true],
  ['U', 'Aquis. Recife', true],
  ['V', 'Margem Orig.', true],
  ['W', 'Margem (%)', false],
  ['input_x', 'Frete X (%)', true],
  ['input_y', 'Frete Y (%)', true],
  ['Z', 'Preço Atacado', false],
  ['AA_efetivo', 'Preço Matriz', false],
  ['note_ab', 'Anotações', true],
  ['AC', 'Sugerido Atacado', false],
  ['AD', 'Preço B Atacado', false],
  ['AE', 'Sugerido Matriz', false],
  ['AF', 'Preço B Matriz', false],
  ['AG', 'Preço Recife', false]
];

const numericColumns = new Set([
  'position', 'input_year',
  'input_old_cost',
  'H_efetivo',
  'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q',
  'R', 'S', 'T', 'U', 'V', 'W',
  'input_x', 'input_y',
  'Z', 'AA_efetivo',
  'AC', 'AD', 'AE', 'AF', 'AG'
]);

function renderOperationalTable(rows) {
  // O container crítico pode ser #operational-table ou #grid
  const container = $('#operational-table') || $('#grid');
  if (!container) return;

  const status = activeUpdateData?.status;
  const isFinalized = status === 'finalizado';
  const canEditAll = status === 'rascunho'
    ? currentUser?.role === 'administrador' || (currentUser?.role === 'operador' && activeUpdateData?.created_by === currentUser.id)
    : status === 'em_analise' && currentUser?.role === 'administrador';
  const canEditManagerFields = status === 'em_analise' && currentUser?.role === 'gerente';

  const visibleColumns = canEditManagerFields
    ? operationalColumns
    : operationalColumns.filter(col => showDetailedColumns || !col[2]);

  // Botão de alternância da visualização
  const toolbar = $('#table-toolbar');
  if (toolbar && canEditManagerFields) {
    toolbar.innerHTML = '';
  } else if (toolbar) {
    toolbar.innerHTML = `
      <button type="button" id="toggle-details" class="btn btn-secondary btn-sm">
        <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="12" cy="12" r="3"></circle>
          <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
        </svg>
        <span>${showDetailedColumns ? 'Visualização Simples' : 'Visualização Fiscais Detalhada'}</span>
      </button>
    `;
    $('#toggle-details')?.addEventListener('click', () => {
      showDetailedColumns = !showDetailedColumns;
      renderOperationalTable(currentRows);
      const form = $('#item-edit-form');
      if (form) {
        for (const field of form.querySelectorAll('.cell-obs,.cell-notes')) field.hidden = !showDetailedColumns;
        for (const name of ['input_x','input_y']) {
          const field = form.elements[name]?.closest('.spreadsheet-cell');
          if (field) field.hidden = !showDetailedColumns;
        }
      }
    });
  }

  if (!rows || rows.length === 0) {
    container.innerHTML = `
      <div class="empty-state">
        <p>Nenhuma linha adicionada a este lote de precificação.</p>
        ${canEditAll && status === 'rascunho' ? `
          <button type="button" class="btn btn-primary btn-sm"  id="empty-add-btn">
            + Adicionar Primeiro Item
          </button>
        ` : ''}
      </div>
    `;
    $('#empty-add-btn')?.addEventListener('click', () => renderItemForm());
    return;
  }

  container.innerHTML = `
    <div class="table-scroll-wrapper">
      <table class="erp-table">
        <thead>
          <tr>
            ${visibleColumns.map(col => `
              <th class="${numericColumns.has(col[0]) ? 'cell-numeric' : ''}">
                ${escapeHtml(col[1])}
              </th>
            `).join('')}
            ${!isFinalized && (canEditAll || canEditManagerFields) ? `<th class="th-actions">Ações</th>` : ''}
          </tr>
        </thead>
        <tbody>
          ${rows.map((item, idx) => `
            <tr>
              ${visibleColumns.map(([key]) => {
                let val = '';
                if (key === 'position') {
                  val = item.position || (idx + 1);
                } else if (key === 'supplier_name') {
                  val = item.supplier_name || '—';
                } else {
                  val = getOperationalValue(item, key);
                }

                if (key === 'C') {
                  const isNacional = String(val).toUpperCase() === 'N';
                  return `
                    <td>
                      <span class="badge ${isNacional ? 'badge-info' : 'badge-purple'}">
                        ${isNacional ? 'Nacional' : 'Importado'}
                      </span>
                    </td>
                  `;
                }

                const isNum = numericColumns.has(key);
                return `
                  <td class="${isNum ? 'cell-numeric' : ''}">
                    ${escapeHtml(isNum ? formatValue(val) : (val ?? '—'))}
                  </td>
                `;
              }).join('')}

              ${!isFinalized && (canEditAll || canEditManagerFields) ? `
                <td class="cell-actions">
                  <div class="table-action-btns">
                    <button type="button" class="btn btn-secondary btn-sm" data-edit-item="${item.id}" title="Editar Linha">
                      Editar
                    </button>
                    ${canEditAll && status === 'rascunho' ? `<button type="button" class="btn btn-ghost btn-sm" data-delete-item="${item.id}" title="Remover Linha">
                      <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
                        <polyline points="3 6 5 6 21 6"></polyline>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                      </svg>
                    </button>` : ''}
                  </div>
                </td>
              ` : ''}
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;

  // Listeners de Editar e Deletar
  container.querySelectorAll('[data-edit-item]').forEach(btn => {
    btn.addEventListener('click', () => {
      const item = currentRows.find(r => String(r.id) === String(btn.dataset.editItem));
      if (item && canEditManagerFields) renderManagerItemForm(item);
      else if (item && canEditAll) renderItemForm(item);
    });
  });

  container.querySelectorAll('[data-delete-item]').forEach(btn => {
    btn.addEventListener('click', () => {
      deleteItem(btn.dataset.deleteItem);
    });
  });
}

/* ==========================================================================
   Formulário de Inserção e Edição de Itens
   ========================================================================== */

function supplierOptions(selectedId = '') {
  return `
    <option value="">Selecione um fornecedor...</option>
    ${suppliers.map(s => `
      <option value="${s.id}" ${String(s.id) === String(selectedId) ? 'selected' : ''}>
        ${escapeHtml(s.name)} (${s.origin === 'N' ? 'Nacional' : 'Importado'})
      </option>
    `).join('')}
  `;
}

function renderItemForm(item = {}) {
  if (activeUpdateData?.status === 'em_analise' && !item.id) {
    const container = $('#itemform');
    if (container) container.textContent = 'Selecione uma linha para editar.';
    return;
  }
  const container = $('#itemform');
  if (!container) return;

  const isEditing = Boolean(item && item.id);
  const titleEl = $('#item-form-title');
  if (titleEl) {
    titleEl.textContent = isEditing
      ? `Editando Linha: ${item.reference || `#${item.id}`}`
      : 'Entrada Linear de Linha (Estilo Planilha)';
  }

  container.innerHTML = `
    <form id="item-edit-form" class="spreadsheet-linear-bar" autocomplete="off">
      <div class="spreadsheet-cell cell-ref">
        <label>Referência *</label>
        <input name="reference" value="${escapeHtml(item.reference || '')}" placeholder="Ex: REF-100" required>
      </div>

      <div class="spreadsheet-cell cell-supplier">
        <label>Fornecedor *</label>
        <select name="supplier_id" required>
          ${supplierOptions(item.supplier_id)}
        </select>
      </div>

      <div class="spreadsheet-cell cell-year">
        <label>Ano Ent.</label>
        <input name="input_year" type="number" value="${escapeHtml(item.input_year ?? '')}" placeholder="AAAA">
      </div>

      <div class="spreadsheet-cell cell-obs" ${showDetailedColumns ? '' : 'hidden'}>
        <label>OBS Ajuste</label>
        <input name="input_obs" value="${escapeHtml(item.input_obs || '')}" placeholder="Ex: 10% AO ANO">
      </div>

      <div class="spreadsheet-cell cell-cost">
        <label>Custo Ant. R$</label>
        <input name="input_old_cost" type="number" step="any" value="${escapeHtml(item.input_old_cost ?? '')}" placeholder="0,00">
      </div>

      <div class="spreadsheet-cell cell-price">
        <label title="Deixe vazio para cálculo automático">PR. Unit. R$</label>
        <input name="input_h_manual" type="number" step="any" value="${escapeHtml(item.input_h_manual ?? '')}" placeholder="Auto (H)">
      </div>

      <div class="spreadsheet-cell cell-percent">
        <label title="Deixe vazio para alíquota do fornecedor">IPI (%)</label>
        <input name="input_ipi" type="number" step="any" value="${escapeHtml(item.input_ipi ?? '')}" placeholder="Auto">
      </div>

      <div class="spreadsheet-cell cell-percent" ${showDetailedColumns ? '' : 'hidden'}>
        <label title="Frete Saída Atacado">Frete X %</label>
        <input name="input_x" type="number" step="any" value="${escapeHtml(item.input_x ?? '0')}" placeholder="0">
      </div>

      <div class="spreadsheet-cell cell-percent" ${showDetailedColumns ? '' : 'hidden'}>
        <label title="Frete Saída M/B">Frete Y %</label>
        <input name="input_y" type="number" step="any" value="${escapeHtml(item.input_y ?? '0')}" placeholder="0">
      </div>

      <div class="spreadsheet-cell cell-price">
        <label>Pr. Atacado Z R$</label>
        <input name="input_z" type="number" step="any" value="${escapeHtml(item.input_z ?? '')}" placeholder="0,00">
      </div>

      <div class="spreadsheet-cell cell-price">
        <label title="Deixe vazio para cálculo automático">Pr. Matriz AA R$</label>
        <input name="input_aa_manual" type="number" step="any" value="${escapeHtml(item.input_aa_manual ?? '')}" placeholder="Auto (AA)">
      </div>

      <div class="spreadsheet-cell cell-notes" ${showDetailedColumns ? '' : 'hidden'}>
        <label>Anotações (AB)</label>
        <input name="note_ab" value="${escapeHtml(item.note_ab || '')}" placeholder="Observações fiscais/comerciais...">
      </div>

      <div class="spreadsheet-cell cell-actions">
        <button type="submit" class="btn btn-primary btn-spreadsheet-add" title="Pressione Enter em qualquer célula para salvar">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="20 6 9 17 4 12"></polyline>
          </svg>
          <span>${isEditing ? 'Salvar' : '+ Inserir'}</span>
        </button>

        ${isEditing ? `
          <button type="button" id="btn-cancel-item" class="btn btn-secondary btn-spreadsheet-cancel" title="Cancelar edição">
            ✕
          </button>
        ` : `
          <button type="button" id="btn-clear-item" class="btn btn-secondary btn-spreadsheet-cancel" title="Limpar células">
            Limpar
          </button>
        `}
      </div>
    </form>
  `;

  container.querySelectorAll('.spreadsheet-cell').forEach(cell => {
    const control = cell.querySelector('input,select');
    const label = cell.querySelector('label');
    if (control && label) {
      control.id = `item-field-${control.name}`;
      label.htmlFor = control.id;
    }
  });

  // Cancelar ou Limpar
  $('#btn-cancel-item')?.addEventListener('click', () => {
    renderItemForm();
  });

  $('#btn-clear-item')?.addEventListener('click', () => {
    const form = $('#item-edit-form');
    if (form) form.reset();
    $('input[name="reference"]')?.focus();
  });

  // Submissão do formulário
  $('#item-edit-form').addEventListener('submit', event => {
    event.preventDefault();
    saveItem(item.id || null);
  });

  // Foco no campo de referência
  setTimeout(() => {
    $('input[name="reference"]')?.focus();
  }, 30);
}

function renderManagerItemForm(item) {
  const editable = [['AC','Sugerido Atacado'],['AD','Preço B Atacado'],['AE','Sugerido Matriz'],['AF','Preço B Matriz'],['AG','Preço Recife']];
  const body = `<form id="manager-item-form" class="admin-form"><label>Anotações<input name="note_ab" value="${escapeHtml(item.note_ab || '')}"></label>${editable.map(([code,label]) => {
    const rawValue = getOperationalValue(item, code);
    const value = rawValue === '' || rawValue === null || rawValue === undefined ? '' : String(rawValue);
    return `<label>${label}<input name="${code}" type="number" step="any" value="${escapeHtml(value)}"></label>`;
  }).join('')}</form>`;
  openModal(`Revisar linha: ${item.reference || item.id}`, body, '<button class="btn btn-secondary" id="manager-cancel">Cancelar</button><button class="btn btn-primary" id="manager-save">Salvar alterações</button>');
  $('#manager-cancel')?.addEventListener('click', closeModal);
  $('#manager-save')?.addEventListener('click', async () => {
    const form = $('#manager-item-form');
    const values = Object.fromEntries(new FormData(form));
    const effective_values = Object.fromEntries(editable
      .filter(([code]) => values[code] !== String(getOperationalValue(item, code) ?? ''))
      .map(([code]) => [code, values[code] === '' ? null : values[code]]));
    const changes = {version:item.version, effective_values};
    if (values.note_ab !== (item.note_ab || '')) changes.note_ab = values.note_ab;
    if (!Object.keys(effective_values).length && !('note_ab' in changes)) { closeModal(); return; }
    try {
      await api(`/items/${item.id}`, {method:'PUT', body:JSON.stringify(changes)});
      closeModal();
      await openUpdate(activeUpdate);
      showToast('Alterações de análise salvas.', 'success');
    } catch (error) { showToast(error.message, 'error'); }
  });
}

function collectFormData() {
  const form = $('#item-edit-form');
  if (!form) return {};
  const data = new FormData(form);

  const payload = {
    reference: (data.get('reference') || '').trim(),
    supplier_id: data.get('supplier_id') || null,
    input_year: data.get('input_year') || null,
    input_obs: data.get('input_obs') || null,
    input_old_cost: data.get('input_old_cost') || null,
    input_h_manual: data.get('input_h_manual') || null,
    input_ipi: data.get('input_ipi') || null,
    input_x: data.get('input_x') || '0',
    input_y: data.get('input_y') || '0',
    input_z: data.get('input_z') || null,
    input_aa_manual: data.get('input_aa_manual') || null,
    note_ab: data.get('note_ab') || null
  };

  return payload;
}

async function saveItem(itemId = null) {
  if (saveInProgress) return;
  saveInProgress = true;
  const selectedUpdate = activeUpdate;
  const button = $('#item-edit-form button[type="submit"]');
  if (button) button.disabled = true;
  try {
    const payload = collectFormData();

    if (!payload.reference) {
      showToast('O campo Referência é obrigatório.', 'warning');
      $('input[name="reference"]')?.focus();
      return;
    }

    if (!payload.supplier_id) {
      showToast('Selecione um fornecedor para a linha.', 'warning');
      $('select[name="supplier_id"]')?.focus();
      return;
    }

    if (itemId) {
      const item = currentRows.find(row => String(row.id) === String(itemId));
      if (item && item.version !== undefined) {
        payload.version = item.version;
      }
    }

    const url = itemId
      ? `/items/${itemId}`
      : `/updates/${selectedUpdate}/items`;

    await api(url, {
      method: itemId ? 'PUT' : 'POST',
      body: JSON.stringify(payload)
    });

    showToast(itemId ? 'Linha atualizada com sucesso!' : 'Linha inserida na planilha!', 'success');
    
    if (String(activeUpdate) !== String(selectedUpdate)) return;
    await openUpdate(selectedUpdate);
    await loadDashboard();

    // Mantém a barra de planilha pronta para inserção contínua
    renderItemForm();
    setTimeout(() => {
      $('input[name="reference"]')?.focus();
    }, 50);

  } catch (error) {
    showToast(error.message, 'error');
  } finally {
    saveInProgress = false;
    if (button) button.disabled = false;
  }
}

async function deleteItem(itemId) {
  if (!await confirmAction('Remover linha', 'Deseja realmente remover esta linha da atualização?', 'Remover linha', true)) return;

  try {
    await api(`/items/${itemId}`, { method: 'DELETE' });
    showToast('Linha removida do lote.', 'success');
    await openUpdate(activeUpdate);
    await loadDashboard();
  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ==========================================================================
   Módulo de Fornecedores
   ========================================================================== */

async function loadSuppliers() {
  const container = $('#supplierlist');
  const badge = $('#supplier-count-badge');
  const query = ($('#supplierq')?.value || '').toLowerCase().trim();

  try {
    if (!suppliers.length || !query) {
      suppliers = await api('/suppliers');
    }

    const filtered = suppliers.filter(s =>
      String(s.name || '').toLowerCase().includes(query)
    );

    if (badge) {
      badge.textContent = `${filtered.length} fornecedor(es)`;
    }

    if (!container) return;

    if (filtered.length === 0) {
      container.innerHTML = `
        <div class="empty-state">
          <p>Nenhum fornecedor localizado com o filtro "${escapeHtml(query)}".</p>
        </div>
      `;
      return;
    }

    container.innerHTML = `
      <table class="erp-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Razão Social / Nome</th>
            <th>Origem</th>
            <th class="cell-numeric">IPI (%)</th>
            <th class="cell-numeric">Simples (%)</th>
            <th class="cell-numeric">Frete (%)</th>
            <th class="cell-numeric">Margem Histórica (%)</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          ${filtered.map(s => {
            const isNacional = s.origin === 'N';
            return `
              <tr>
                <td>#${s.id}</td>
                <td><strong>${escapeHtml(s.name)}</strong></td>
                <td>
                  <span class="badge ${isNacional ? 'badge-info' : 'badge-purple'}">
                    ${isNacional ? 'Nacional' : 'Importado'}
                  </span>
                </td>
                <td class="cell-numeric">${escapeHtml(formatValue(s.ipi))}%</td>
                <td class="cell-numeric">${escapeHtml(formatValue(s.simples))}%</td>
                <td class="cell-numeric">${escapeHtml(formatValue(s.freight))}%</td>
                <td class="cell-numeric">${escapeHtml(formatValue(s.margin_old))}%</td>
                <td>
                  <span class="badge badge-success">Ativo</span>
                </td>
              </tr>
            `;
          }).join('')}
        </tbody>
      </table>
    `;
  } catch (error) {
    console.error('Erro ao carregar fornecedores:', error);
  }
}

/* ==========================================================================
   Módulo de Parâmetros Globais
   ========================================================================== */

async function loadSettings() {
  const container = $('#settingslist');
  if (!container) return;

  try {
    const settings = await api('/settings');

    const grouped = {};
    settings.forEach(item => {
      const cat = item.category || 'Geral';
      if (!grouped[cat]) grouped[cat] = [];
      grouped[cat].push(item);
    });

    const isAdmin = currentUser && currentUser.role === 'administrador';

    container.innerHTML = Object.entries(grouped).map(([category, items]) => `
      <div class="settings-category-card">
        <div class="category-card-header">
          <span>${escapeHtml(category)}</span>
          <span class="badge badge-neutral">${items.length} parâmetro(s)</span>
        </div>
        <table class="settings-table">
          <thead>
            <tr>
              <th>Parâmetro</th>
              <th>Valor Atual</th>
              ${isAdmin ? '<th class="text-right">Ação</th>' : ''}
            </tr>
          </thead>
          <tbody>
            ${items.map(s => `
              <tr>
                <td>
                  <div class="setting-name">${escapeHtml(s.name || s.key)}</div>
                  <div class="setting-desc">${escapeHtml(s.description || s.key)}</div>
                </td>
                <td>
                  <span class="setting-val">${escapeHtml(formatSettingValue(s))}</span>
                </td>
                ${isAdmin ? `
                  <td class="text-right">
                    <button type="button" class="btn btn-secondary btn-sm" data-edit-setting="${escapeHtml(s.key)}">
                      Editar
                    </button>
                  </td>
                ` : ''}
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `).join('');

    if (isAdmin) {
      container.querySelectorAll('[data-edit-setting]').forEach(btn => {
        btn.addEventListener('click', () => {
          const key = btn.dataset.editSetting;
          const setting = settings.find(s => s.key === key);
          if (setting) openEditSettingModal(setting);
        });
      });
    }
  } catch (error) {
    console.error('Erro ao carregar parâmetros:', error);
  }
}

async function loadAdminTab(tab) {
  if (!currentUser || currentUser.role !== 'administrador') return;
  adminTab = tab;
  const root = $('#admin-content');
  if (!root) return;
  $$('#page-admin [data-admin-tab]').forEach(button => button.classList.toggle('active', button.dataset.adminTab === tab));
  try {
    if (tab === 'users') {
      const users = await api('/admin/users');
      root.innerHTML = `<div class="admin-heading"><h3>Usuários</h3><button class="btn btn-primary" id="create-user">Cadastrar usuário</button></div><div class="table-scroll-wrapper"><table class="erp-table"><thead><tr><th>Nome</th><th>Usuário</th><th>Perfil</th><th>Status</th><th>Ação</th></tr></thead><tbody>${users.map(user => `<tr><td>${escapeHtml(user.name)}</td><td>${escapeHtml(user.username)}</td><td>${escapeHtml(user.role)}</td><td>${user.active ? 'Ativo' : 'Inativo'}</td><td><button class="btn btn-secondary btn-sm" data-user-edit="${user.id}">Editar</button></td></tr>`).join('')}</tbody></table></div>`;
      $('#create-user')?.addEventListener('click', () => editAdminUser());
      root.querySelectorAll('[data-user-edit]').forEach(button => button.addEventListener('click', () => editAdminUser(users.find(user => user.id === Number(button.dataset.userEdit)))));
    } else if (tab === 'suppliers') {
      const rows = await api('/admin/suppliers');
      root.innerHTML = `<div class="admin-heading"><h3>Fornecedores</h3><button class="btn btn-primary" id="create-supplier">Cadastrar fornecedor</button></div><div class="table-scroll-wrapper"><table class="erp-table"><thead><tr><th>Nome</th><th>Origem</th><th>IPI</th><th>Simples</th><th>Frete</th><th>Margem</th><th>Status</th><th>Ações</th></tr></thead><tbody>${rows.map(s => `<tr><td>${escapeHtml(s.name)}</td><td>${escapeHtml(s.origin)}</td><td>${escapeHtml(s.ipi)}</td><td>${escapeHtml(s.simples)}</td><td>${escapeHtml(s.freight)}</td><td>${escapeHtml(s.margin_old)}</td><td>${s.active ? 'Ativo' : 'Inativo'}</td><td><button class="btn btn-secondary btn-sm" data-supplier-edit="${s.id}">Editar</button> <button class="btn btn-ghost btn-sm" data-supplier-toggle="${s.id}" data-active="${s.active ? '1' : '0'}">${s.active ? 'Desativar' : 'Reativar'}</button></td></tr>`).join('')}</tbody></table></div>`;
      $('#create-supplier')?.addEventListener('click', () => editAdminSupplier());
      root.querySelectorAll('[data-supplier-edit]').forEach(button => button.addEventListener('click', () => editAdminSupplier(rows.find(s => s.id === Number(button.dataset.supplierEdit)))));
      root.querySelectorAll('[data-supplier-toggle]').forEach(button => button.addEventListener('click', async () => { try { const supplier=rows.find(s => s.id === Number(button.dataset.supplierToggle)); await api(`/admin/suppliers/${supplier.id}`, {method:'PUT',body:JSON.stringify({...supplier,active:!supplier.active})}); suppliers=[]; await loadAdminTab('suppliers'); } catch(error) { showToast(error.message,'error'); } }));
    } else if (tab === 'audit') {
      let cursor = null;
      const showAudit = async () => {
        const response = await api('/admin/audit' + (cursor ? `?before=${cursor}` : ''));
        if (adminTab !== 'audit') return;
        cursor = response.next_cursor;
        root.innerHTML = `<div class="admin-heading"><h3>Auditoria</h3></div><div class="table-scroll-wrapper"><table class="erp-table"><thead><tr><th>Data UTC</th><th>Usuário</th><th>Ação</th><th>Registro</th><th>Alterações</th></tr></thead><tbody>${response.items.map(a => `<tr><td>${escapeHtml(a.created_at)}</td><td>${escapeHtml(a.actor || 'Sistema')}</td><td>${escapeHtml(a.action)}</td><td>${escapeHtml(a.entity)} #${escapeHtml(a.entity_id)}</td><td><details><summary>Ver</summary><pre>${escapeHtml(a.old_values || '—')} → ${escapeHtml(a.new_values || '—')}</pre></details></td></tr>`).join('')}</tbody></table></div><button id="audit-next" class="btn btn-secondary" ${cursor ? '' : 'disabled'}>Anteriores</button>`;
        $('#audit-next')?.addEventListener('click',showAudit);
      };
      await showAudit();
    } else {
      const settings = await api('/settings');
      const grouped = {};
      settings.forEach(item => (grouped[item.category || 'Geral'] ||= []).push(item));
      root.innerHTML = Object.entries(grouped).map(([category, items]) => `<section class="settings-category-card"><div class="category-card-header">${escapeHtml(category)}</div><table class="settings-table"><tbody>${items.map(s => `<tr><td><strong>${escapeHtml(s.name || s.key)}</strong><div class="setting-desc">${escapeHtml(s.description || '')}</div></td><td>${escapeHtml(formatSettingValue(s))}</td><td><button class="btn btn-secondary btn-sm" data-edit-setting="${escapeHtml(s.key)}">Editar</button></td></tr>`).join('')}</tbody></table></section>`).join('');
      root.querySelectorAll('[data-edit-setting]').forEach(button => button.addEventListener('click', () => { const setting = settings.find(s => s.key === button.dataset.editSetting); if (setting) openEditSettingModal(setting); }));
    }
  } catch (error) { showToast(error.message, 'error'); }
}

function editAdminUser(user = {}) {
  const isEdit = Boolean(user.id);
  openModal(isEdit ? 'Editar usuário' : 'Cadastrar usuário', `<form id="admin-user-form" class="admin-form"><label>Nome<input name="name" required value="${escapeHtml(user.name || '')}"></label>${isEdit ? '' : '<label>Usuário<input name="username" required></label>'}<label>Perfil<select name="role"><option value="operador" ${user.role === 'operador' ? 'selected' : ''}>Operador</option><option value="gerente" ${user.role === 'gerente' ? 'selected' : ''}>Gerente</option><option value="administrador" ${user.role === 'administrador' ? 'selected' : ''}>Administrador</option></select></label><label>${isEdit ? 'Nova senha (opcional)' : 'Senha (mínimo 10 caracteres)'}<input name="password" type="password" ${isEdit ? '' : 'required'} minlength="10" autocomplete="new-password"></label>${isEdit ? `<label class="admin-checkbox"><input type="checkbox" name="active" ${user.active ? 'checked' : ''}> Conta ativa</label>` : ''}</form>`, '<button class="btn btn-secondary" id="admin-cancel">Cancelar</button><button class="btn btn-primary" id="admin-save">Salvar</button>');
  $('#admin-cancel')?.addEventListener('click', closeModal);
  $('#admin-save')?.addEventListener('click', async () => { const form = $('#admin-user-form'); if (!form.reportValidity()) return; const data = Object.fromEntries(new FormData(form)); data.active = form.elements.active ? form.elements.active.checked : true; try { await api(isEdit ? `/admin/users/${user.id}` : '/admin/users', {method:isEdit?'PUT':'POST', body:JSON.stringify(data)}); closeModal(); loadAdminTab('users'); } catch (error) { showToast(error.message, 'error'); } });
}

function editAdminSupplier(supplier = {}) {
  const isEdit = Boolean(supplier.id);
  openModal(isEdit ? 'Editar fornecedor' : 'Cadastrar fornecedor', `<form id="admin-supplier-form" class="admin-form"><label>Nome<input name="name" required value="${escapeHtml(supplier.name || '')}"></label><label>Origem<select name="origin"><option value="N" ${supplier.origin === 'N' ? 'selected' : ''}>Nacional</option><option value="I" ${supplier.origin === 'I' ? 'selected' : ''}>Importado</option></select></label>${[['ipi','IPI'],['simples','Simples'],['freight','Frete'],['margin_old','Margem histórica'],['margin_manual','Margem manual']].map(([key,label]) => `<label>${label}<input name="${key}" type="number" step="any" value="${escapeHtml(supplier[key] || '')}"></label>`).join('')}${isEdit ? `<label class="admin-checkbox"><input type="checkbox" name="active" ${supplier.active ? 'checked' : ''}> Fornecedor ativo</label>` : ''}</form>`, '<button class="btn btn-secondary" id="admin-cancel">Cancelar</button><button class="btn btn-primary" id="admin-save">Salvar</button>');
  $('#admin-cancel')?.addEventListener('click', closeModal);
  $('#admin-save')?.addEventListener('click', async () => { const form=$('#admin-supplier-form'); if (!form.reportValidity()) return; const data=Object.fromEntries(new FormData(form)); for (const field of ['ipi','simples','freight','margin_old']) if (data[field] === '') data[field] = '0'; data.active = form.elements.active ? form.elements.active.checked : true; try { await api(isEdit?`/admin/suppliers/${supplier.id}`:'/admin/suppliers',{method:isEdit?'PUT':'POST',body:JSON.stringify(data)}); suppliers=[]; closeModal(); loadAdminTab('suppliers'); } catch(error) { showToast(error.message,'error'); } });
}

function openEditSettingModal(setting) {
  const bodyHtml = `
    <form id="setting-modal-form">
      <div class="form-group" >
        <label>Parâmetro</label>
        <input class="setting-name-input" value="${escapeHtml(setting.name || setting.key)}" disabled>
      </div>
      <div class="form-group" >
        <label>Valor atual ${percentageSettingKeys.has(setting.key) ? '(%)' : ''}</label>
        <input id="modal-setting-value" type="number" value="${escapeHtml(settingInputValue(setting))}" step="any" required>
        <small class="section-subtitle">${escapeHtml(setting.description || (percentageSettingKeys.has(setting.key) ? 'Informe o valor em porcentagem.' : 'Informe o valor do parâmetro conforme a planilha.'))}</small>
      </div>
    </form>
  `;

  const footerHtml = `
    <button type="button" class="btn btn-secondary" id="modal-cancel-btn">Cancelar</button>
    <button type="button" class="btn btn-primary" id="modal-save-btn">Salvar Alteração</button>
  `;

  openModal(`Alterar: ${setting.name || setting.key}`, bodyHtml, footerHtml);

  $('#modal-cancel-btn')?.addEventListener('click', closeModal);
  $('#modal-save-btn')?.addEventListener('click', async () => {
    const valInput = $('#modal-setting-value');
    const val = (valInput?.value || '').trim();

    if (val === '' || !Number.isFinite(Number(val))) {
      showToast('O valor não pode estar vazio.', 'warning');
      return;
    }

    try {
      await api(`/settings/${setting.key}`, {
        method: 'POST',
        body: JSON.stringify({ value: shiftDecimal(val, percentageSettingKeys.has(setting.key) ? -2 : 0) })
      });

      showToast(`Parâmetro ${setting.name || setting.key} atualizado!`, 'success');
      closeModal();
      await loadSettings();
    } catch (error) {
      showToast(error.message, 'error');
    }
  });
}

/* ==========================================================================
   Inicialização do Sistema e Event Listeners
   ========================================================================== */

document.addEventListener('DOMContentLoaded', async () => {
  applyTheme(localStorage.getItem('priceflow-theme') || 'light');
  // Mobile Sidebar Toggle
  $('#sidebar-toggle-btn')?.addEventListener('click', openSidebar);
  $('#sidebar-collapse-btn')?.addEventListener('click', () => {
    document.body.classList.toggle('sidebar-collapsed');
    localStorage.setItem('priceflow-sidebar-collapsed', document.body.classList.contains('sidebar-collapsed') ? '1' : '0');
  });
  if (localStorage.getItem('priceflow-sidebar-collapsed') === '1') document.body.classList.add('sidebar-collapsed');
  $('#theme-toggle')?.addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
  $('#user-profile-badge')?.addEventListener('click', event => { if (!event.target.closest('#logout-btn')) openProfile(); });
  $('#toggle-password')?.addEventListener('click', event => {
    const password = $('#password');
    if (!password) return;
    const visible = password.type === 'password';
    password.type = visible ? 'text' : 'password';
    event.currentTarget.textContent = visible ? 'Ocultar' : 'Mostrar';
    event.currentTarget.setAttribute('aria-label', visible ? 'Ocultar senha' : 'Mostrar senha');
  });
  $('#sidebar-close-btn')?.addEventListener('click', closeSidebar);
  $('#sidebar-backdrop')?.addEventListener('click', closeSidebar);

  // Modal Close
  $('#modal-close-btn')?.addEventListener('click', closeModal);
  document.addEventListener('keydown', event => {
    const modal = $('#erp-modal');
    if (modal?.hidden) return;
    if (event.key === 'Escape') closeModal();
    if (event.key === 'Tab') {
      const nodes = [...modal.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),a[href]')];
      const first = nodes[0], last = nodes.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  });

  // Autenticação
  $('#login-form')?.addEventListener('submit', login);
  $('#logout-btn')?.addEventListener('click', logout);

  // Criação de Lotes / Atualizações
  $('#form-create-update')?.addEventListener('submit', createUpdate);
  $('#create-update')?.addEventListener('click', createUpdate);

  // Botão de novo item no header do lote
  $('#btn-toggle-entry-form')?.addEventListener('click', () => {
    renderItemForm();
    setTimeout(() => {
      $('input[name="reference"]')?.focus();
    }, 50);
  });

  // Busca de Fornecedores com debounce
  let searchTimer;
  $('#supplierq')?.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadSuppliers, 250);
  });

  // Navegação do Menu Lateral
  $$('#main-nav a[data-page]').forEach(link => {
    link.addEventListener('click', event => {
      event.preventDefault();
      const page = link.dataset.page;
      showPage(page);

      if (page === 'suppliers') loadSuppliers();
      if (page === 'settings') loadSettings();
      if (page === 'prices') refresh();
    });
  });
  $$('#page-admin [data-admin-tab]').forEach(button => button.addEventListener('click', () => loadAdminTab(button.dataset.adminTab)));

  // Mudança de Hash na URL
  window.addEventListener('hashchange', () => {
    const page = window.location.hash.slice(1);
    showPage(page, false);
  });

  // Checagem automática de sessão persistida
  const loggedIn = await checkSession();
  if (!loggedIn) {
    handleUnauthorized();
  }
});
