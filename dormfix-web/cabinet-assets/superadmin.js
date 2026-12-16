import { api, query } from "./api.js";
import { escape, feedback, hero, icon, login, pagination, profileView, shell } from "./views.js";

const app = document.querySelector("#app");
const dialog = document.querySelector("#dialog");
const toasts = document.querySelector("#toasts");
const session = "dormfix-superadmin-session";
const pageSize = 20;
const nav = [["commandants", "Коменданты", "people"], ["profile", "Профиль", "profile"]];
const state = {
  token: "",
  profile: null,
  dormitories: [],
  accounts: new Map(),
  page: 0,
  filter: "",
  activity: "",
  request: null,
};
let toastTimer;

function showLogin(message = "") {
  state.request?.abort();
  if (dialog.open) dialog.close();
  state.token = "";
  state.profile = null;
  state.page = 0;
  state.filter = "";
  state.activity = "";
  state.dormitories = [];
  state.accounts.clear();
  sessionStorage.removeItem(session);
  app.innerHTML = login("superadmin", message);
  app.setAttribute("aria-busy", "false");
}

function enter(profile, token) {
  if (profile.role !== "superadmin") throw new Error("Этот кабинет доступен главному администратору.");
  state.profile = profile;
  state.token = token;
  sessionStorage.setItem(session, token);
  app.innerHTML = shell(profile, nav);
  app.setAttribute("aria-busy", "false");
  render();
}

async function request(path, options = {}) {
  const token = state.token;
  try {
    return await api(path, { ...options, token });
  } catch (error) {
    if (error.status === 401 && token === state.token) showLogin("Войдите снова, чтобы продолжить.");
    throw error;
  }
}

function showError(container, message) {
  const error = container.querySelector(".error");
  if (error) {
    error.textContent = message;
    error.hidden = false;
  }
}

function notify(message) {
  clearTimeout(toastTimer);
  toasts.innerHTML = `<div class="toast">${escape(message)}</div>`;
  toastTimer = setTimeout(() => { toasts.textContent = ""; }, 4200);
}

function dormitoryOptions(value, placeholder) {
  return `<option value="">${placeholder}</option>` + state.dormitories.map((item) =>
    `<option value="${item.id}" ${String(item.id) === String(value) ? "selected" : ""}>Общежитие №${escape(item.number)}</option>`
  ).join("");
}

function render() {
  if (!state.profile) return;
  state.request?.abort();
  const route = location.hash === "#profile" ? "profile" : "commandants";
  for (const link of app.querySelectorAll("[data-route]")) {
    if (link.dataset.route === route) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const main = app.querySelector("#content");
  if (route === "profile") {
    main.innerHTML = profileView(state.profile);
  } else {
    main.innerHTML = `${hero("Коменданты", "Управление аккаунтами во всех общежитиях", `<button class="btn hero-button" type="button" data-action="create" disabled>${icon("plus")} Добавить коменданта</button>`)}
      <section class="panel" aria-labelledby="accounts-title">
        <div class="panel-head"><h2 id="accounts-title">Аккаунты комендантов</h2>
          <div class="toolbar">
            <select id="dormitory-filter" aria-label="Общежитие">${dormitoryOptions(state.filter, "Все общежития")}</select>
            <select id="activity-filter" aria-label="Доступ">
              <option value="">Любой доступ</option>
              <option value="true" ${state.activity === "true" ? "selected" : ""}>Активные</option>
              <option value="false" ${state.activity === "false" ? "selected" : ""}>Отключённые</option>
            </select>
            <button type="button" class="btn secondary" data-action="refresh">${icon("refresh")} Обновить</button>
          </div>
        </div>
        <div id="account-list"></div>
      </section>`;
    void loadAccounts();
  }
}

function accountRows(rows) {
  return `<div class="data-table commandants-table">
    <div class="table-labels" aria-hidden="true"><span>ФИО</span><span>Телефон</span><span>Общежитие</span><span>Доступ</span><span></span></div>
    ${rows.map((row) => `<article class="item-row">
      <div class="item-main">
        <span class="category-icon">${icon("profile")}</span>
        <div><strong>${escape(row.full_name)}</strong></div>
      </div>
      <div class="row-cell">${escape(row.phone)}</div>
      <div class="row-cell"><span class="mobile-label">Общежитие </span>№ ${escape(row.dormitory_number)}</div>
      <span class="row-status badge ${row.is_active ? "completed" : "cancelled"}">${row.is_active ? "Активен" : "Отключён"}</span>
      <div class="row-action"><button type="button" class="btn secondary" data-action="manage" data-id="${row.id}">Управлять</button></div>
    </article>`).join("")}
  </div>`;
}

async function loadAccounts() {
  const target = document.querySelector("#account-list");
  if (!target) return;
  state.request?.abort();
  const controller = new AbortController();
  state.request = controller;
  const { signal } = controller;
  const page = state.page;
  target.setAttribute("aria-busy", "true");
  target.innerHTML = feedback("Загружаем комендантов…");
  try {
    const [dormitories, entries] = await Promise.all([
      request("/admin/dormitories", { signal }),
      request("/admin/commandants" + query({
        dormitory_id: state.filter, is_active: state.activity, limit: pageSize + 1, offset: page * pageSize,
      }), { signal }),
    ]);
    if (signal.aborted || !target.isConnected) return;
    state.dormitories = dormitories;
    app.querySelector("#dormitory-filter").innerHTML = dormitoryOptions(state.filter, "Все общежития");
    app.querySelector('[data-action="create"]').disabled = !dormitories.length;
    const rows = entries.slice(0, pageSize);
    state.accounts = new Map(rows.map((account) => [account.id, account]));
    if (!rows.length && page > 0) {
      state.page -= 1;
      void loadAccounts();
    } else {
      target.innerHTML = rows.length
        ? accountRows(rows) + pagination(page, entries.length > pageSize)
        : feedback("Коменданты не найдены", "Измените фильтр или добавьте аккаунт.");
    }
  } catch (error) {
    if (!signal.aborted && target.isConnected) {
      target.innerHTML = feedback("Не удалось загрузить список", error.message, true);
    }
  } finally {
    if (state.request === controller) target.setAttribute("aria-busy", "false");
  }
}

function modal(title, content) {
  dialog.innerHTML = `<div class="dialog-head">
    <h2 id="dialog-title">${escape(title)}</h2>
    <button class="icon-btn" type="button" data-action="close" aria-label="Закрыть">${icon("close")}</button>
  </div><div class="dialog-body">${content}</div>`;
  if (!dialog.open) dialog.showModal();
  else dialog.querySelector('[data-action="close"]').focus();
  dialog.scrollTop = 0;
}

function passwordInput() {
  return `<div class="field"><label for="commandant-password">Пароль для входа</label><span class="password-field">
    <input id="commandant-password" name="password" type="password" minlength="8" maxlength="128" autocomplete="new-password" required>
    <button type="button" class="icon-btn" data-action="password" aria-label="Показать пароль" aria-pressed="false">${icon("eye")}</button>
  </span><small class="field-hint">От 8 до 128 символов</small></div>`;
}

function dialogForm(mode, id, fields, label, variant = "primary") {
  return `<form class="form" data-form="${mode}" data-id="${id}">
    ${fields}
    <div class="error" role="alert" hidden></div>
    <div class="dialog-actions">
      <button type="button" class="btn secondary" data-action="close">Отмена</button>
      <button type="submit" class="btn ${variant}">${label}</button>
    </div>
  </form>`;
}

function editForm(account) {
  const editing = Boolean(account);
  const fields = `<label class="field"><span>ФИО коменданта</span><input name="full_name" value="${escape(account?.full_name)}" maxlength="150" autocomplete="name" required></label>
    <label class="field"><span>Телефон</span><input name="phone" type="tel" inputmode="tel" value="${escape(account?.phone)}" maxlength="40" autocomplete="tel" placeholder="+7 900 000-00-00" required></label>
    <div class="field"><label for="account-dormitory">Общежитие</label><select id="account-dormitory" name="dormitory_id" required>${dormitoryOptions(account?.dormitory_id ?? state.filter, "Выберите общежитие")}</select></div>
    ${editing ? "" : passwordInput()}`;
  modal(
    editing ? "Редактировать коменданта" : "Добавить коменданта",
    dialogForm(editing ? "edit" : "create", account?.id ?? "", fields, editing ? "Сохранить" : "Создать аккаунт"),
  );
}

function manage(account) {
  const action = (name, label, variant = "secondary") =>
    `<button type="button" class="btn ${variant}" data-action="${name}" data-id="${account.id}">${label}</button>`;
  modal(account.full_name, `<dl class="detail-facts">
      <div><dt>Телефон</dt><dd>${escape(account.phone)}</dd></div>
      <div><dt>Общежитие</dt><dd>№ ${escape(account.dormitory_number)}</dd></div>
      <div><dt>Доступ</dt><dd>${account.is_active ? "Активен" : "Отключён"}</dd></div>
    </dl>
    <div class="commandant-actions">
      ${action("edit", "Редактировать")}
      ${action("reset", "Сбросить пароль")}
      ${action("activity", account.is_active ? "Отключить доступ" : "Включить доступ")}
      ${action("delete", "Удалить аккаунт", "danger")}
    </div>`);
}

function confirmAction(mode, account) {
  const settings = {
    reset: ["Сбросить пароль", "Сбросить пароль", "primary", "После смены пароля текущие сеансы завершатся."],
    activity: account.is_active
      ? ["Отключить доступ", "Отключить", "danger", "Комендант выйдет из кабинета и потеряет доступ."]
      : ["Включить доступ", "Включить", "primary", "Комендант снова сможет войти в кабинет."],
    delete: ["Удалить аккаунт", "Удалить", "danger", "Операция необратима. Аккаунты с историей заявок можно отключить."],
  };
  const [title, label, variant, description] = settings[mode];
  const fields = `<p>${escape(account.full_name)} · Общежитие №${escape(account.dormitory_number)}</p>
    <p>${description}</p>${mode === "reset" ? passwordInput() : ""}`;
  modal(title, dialogForm(mode, account.id, fields, label, variant));
}

async function submit(form) {
  const button = form.querySelector('button[type="submit"]');
  if (button.disabled) return;
  button.disabled = true;
  form.querySelector(".error").hidden = true;
  const body = Object.fromEntries(new FormData(form));
  const { form: mode, id } = form.dataset;
  try {
    if (mode === "login") {
      const session = await api("/auth/login", { method: "POST", body });
      enter(await api("/auth/me", { token: session.access_token }), session.access_token);
      return;
    }

    const endpoint = "/admin/commandants";
    if (mode === "create" || mode === "edit") {
      body.dormitory_id = Number(body.dormitory_id);
      await request(mode === "create" ? endpoint : endpoint + "/" + id, {
        method: mode === "create" ? "POST" : "PATCH", body,
      });
    } else if (mode === "reset") {
      await request(`${endpoint}/${id}/password`, { method: "POST", body });
    } else if (mode === "activity") {
      const account = state.accounts.get(Number(id));
      await request(`${endpoint}/${id}/active`, { method: "PATCH", body: { is_active: !account.is_active } });
    } else {
      await request(`${endpoint}/${id}`, { method: "DELETE" });
    }
    if (form.isConnected) dialog.close();
    notify({
      create: "Аккаунт коменданта создан.",
      edit: "Данные сохранены.",
      reset: "Пароль изменён.",
      activity: "Доступ обновлён.",
      delete: "Аккаунт удалён.",
    }[mode]);
    void loadAccounts();
  } catch (error) {
    if (form.isConnected) showError(form, error.message);
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("submit", (event) => {
  if (!event.target.dataset.form) return;
  event.preventDefault();
  void submit(event.target);
});

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const { action, id } = button.dataset;
  if (action === "logout") showLogin();
  else if (action === "skip") {
    event.preventDefault();
    app.querySelector("#content").focus();
  } else if (action === "close") dialog.close();
  else if (action === "password") {
    const field = button.parentElement.querySelector("input");
    const reveal = field.type === "password";
    field.type = reveal ? "text" : "password";
    button.setAttribute("aria-pressed", String(reveal));
    button.setAttribute("aria-label", reveal ? "Скрыть пароль" : "Показать пароль");
  } else if (action === "refresh" || action === "previous" || action === "next") {
    if (action === "previous") state.page -= 1;
    if (action === "next") state.page += 1;
    void loadAccounts();
  } else if (action === "create") editForm();
  else if (id) {
    const account = state.accounts.get(Number(id));
    if (!account) return;
    if (action === "manage") manage(account);
    else if (action === "edit") editForm(account);
    else confirmAction(action, account);
  }
});

document.addEventListener("change", (event) => {
  if (event.target.id === "dormitory-filter") state.filter = event.target.value;
  else if (event.target.id === "activity-filter") state.activity = event.target.value;
  else return;
  state.page = 0;
  void loadAccounts();
});
window.addEventListener("hashchange", render);

const savedToken = sessionStorage.getItem(session);
if (savedToken) {
  app.innerHTML = feedback("Открываем кабинет…");
  api("/auth/me", { token: savedToken }).then((profile) => enter(profile, savedToken)).catch((error) => showLogin(error.message));
} else {
  showLogin();
}
