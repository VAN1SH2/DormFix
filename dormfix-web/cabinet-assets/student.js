import { api, query } from "./api.js";
import { createPhotoGallery } from "./photos.js";
import {
  brand, categories, escape, feedback, formatCodeExpiry, hero, icon, options, pagination,
  profileView, requestDetail, shell, statuses, workerCard,
} from "./views.js";

const nav = [
  ["requests", "Мои заявки", "inbox"],
  ["new", "Новая заявка", "plus"],
  ["profile", "Профиль", "profile"],
];
const app = document.querySelector("#app");
const dialog = document.querySelector("#dialog");
const photos = createPhotoGallery(dialog, request);
const toasts = document.querySelector("#toasts");
const session = "dormfix-resident-session";
const pageSize = 12;
const codePattern = "[A-Za-z0-9_\\-]{43}";
const telegramBot = document.body.dataset.telegramBot;
const maxPhotos = 3;
const maxPhotoBytes = 8 * 1024 * 1024;
const photoTypes = new Set(["image/jpeg", "image/png", "image/webp"]);
const attachments = [];
let profile = null;
let token = "";
let status = "";
let page = 0;
let listing;
let dialogRequest;
let toastTimer;
let notice = "";

function setRoute(route) {
  if (location.hash === "#" + route) render();
  else location.hash = route;
}

function roomInvitation() {
  return /^#register\/([A-Za-z0-9_-]{43})$/.exec(location.hash)?.[1] || "";
}

function route() {
  const name = location.hash.slice(1);
  if (!profile) return roomInvitation() ? "register" : ["register", "set-password"].includes(name) ? name : "login";
  return nav.some(([id]) => id === name) ? name : "requests";
}

function showNotice(message) {
  clearTimeout(toastTimer);
  toasts.textContent = "";
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  toasts.append(toast);
  toastTimer = setTimeout(() => { toasts.textContent = ""; }, 4200);
}

function showError(container, message) {
  const error = container.querySelector(".error");
  if (error) {
    error.textContent = message;
    error.hidden = false;
  }
}

function logout(message = "") {
  sessionStorage.removeItem(session);
  listing?.abort();
  dialogRequest?.abort();
  if (dialog.open) dialog.close();
  token = "";
  profile = null;
  status = "";
  page = 0;
  notice = message;
  setRoute("login");
}

async function request(path, options = {}) {
  const currentToken = token;
  try {
    return await api(path, { ...options, token: currentToken });
  } catch (error) {
    if (error.status === 401 && currentToken && currentToken === token) {
      logout("Войдите снова, чтобы продолжить.");
    }
    throw error;
  }
}

function passwordInput(autocomplete, limits) {
  return `<div class="field"><label for="student-password">Пароль</label><span class="password-field">
    <input id="student-password" name="password" type="password" autocomplete="${autocomplete}" ${limits} required>
    <button class="icon-btn" type="button" data-action="password" aria-label="Показать пароль" aria-pressed="false">${icon("eye")}</button>
  </span></div>`;
}

function formField(label, name, attributes) {
  return `<label class="field"><span>${label}</span><input name="${name}" ${attributes} required></label>`;
}

function loginView(mode) {
  const invitation = mode === "register" ? roomInvitation() : "";
  const text = {
    login: ["Кабинет жильца", "Войдите, чтобы подать заявку или узнать её статус.", "Войти"],
    register: ["Регистрация жильца", invitation ? "Введите данные для регистрации." : "Введите данные и код комнаты, который выдал комендант.", "Зарегистрироваться"],
    "set-password": ["Установка пароля", "Получите одноразовый код в Telegram и придумайте пароль для входа.", "Сохранить пароль"],
  };
  const [title, description, submit] = text[mode];
  const telephone = 'type="tel" inputmode="tel" autocomplete="username" maxlength="40" placeholder="+7 900 000-00-00"';
  const codeAttributes = `type="text" minlength="43" maxlength="43" pattern="${codePattern}" autocapitalize="off" spellcheck="false"`;
  const fields = {
    login: formField("Телефон", "login", telephone),
    register: formField("ФИО", "full_name", 'type="text" maxlength="150" autocomplete="name"')
      + formField("Телефон", "phone", telephone)
      + (invitation ? `<input type="hidden" name="invite_code" value="${escape(invitation)}">` : formField("Код комнаты", "invite_code", codeAttributes)),
    "set-password": formField("Код из Telegram", "code", codeAttributes),
  };
  const links = mode === "login"
    ? '<a href="#register">Зарегистрироваться</a><a href="#set-password">Установить пароль через Telegram</a>'
    : `${invitation && /^[A-Za-z0-9_]{5,32}$/.test(telegramBot || "") ? `<a href="https://t.me/${telegramBot}?start=r_${escape(invitation)}" referrerpolicy="no-referrer">Продолжить в Telegram</a>` : ""}<a href="#login">Вернуться ко входу</a>`;
  return `<main class="auth">
    <div class="auth-scene">
      ${brand()}
      <div class="scene-copy">
        <h2>Ремонт в<br><span class="highlight">общежитии</span></h2>
        <p>Заявки на ремонт в студенческих общежитиях Сибирского федерального университета.</p>
      </div>
      <div class="scene-footer">Учебный проект СФУ</div>
    </div>
    <div class="auth-panel">
      ${brand(true)}
      <div class="auth-content">
        <div class="auth-kicker">${icon("building")} DormFix</div>
        <h1>${title}</h1>
        <p>${description}</p>
        <form class="form" data-form="${mode}">
          ${fields[mode]}
          ${passwordInput(mode === "login" ? "current-password" : "new-password", mode === "login" ? 'maxlength="1024"' : 'minlength="8" maxlength="128"')}
          <div class="error" role="alert" ${notice ? "" : "hidden"}>${escape(notice)}</div>
          <button class="btn primary" type="submit">${submit}</button>
        </form>
        <div class="auth-other">${links}</div>
      </div>
    </div>
  </main>`;
}

function listView(location) {
  return `${hero("Мои заявки", location, `<a href="#new" class="btn hero-button">${icon("plus")} Новая заявка</a>`)}
    <section class="worker-list" aria-labelledby="student-list-title">
      <div class="section-head">
        <h2 id="student-list-title">Список заявок</h2>
        <div class="toolbar">
          <select aria-label="Статус заявки" id="status-filter">${options({ "": "Все статусы", ...statuses }, status)}</select>
          <button class="btn secondary" type="button" data-action="refresh">${icon("refresh")} Обновить</button>
        </div>
      </div>
      <div id="student-list"></div>
    </section>`;
}

function updateAttachments(form) {
  form.querySelector(".attachment-list").innerHTML = attachments.map(({ file, url }, index) => `
    <li class="attachment-preview">
      <img src="${escape(url)}" alt="">
      <span class="attachment-name" title="${escape(file.name)}">${escape(file.name)}</span>
      <button class="icon-btn remove-attachment" type="button" data-action="remove-photo" data-index="${index}" aria-label="Убрать фото ${escape(file.name)}">${icon("close")}</button>
    </li>`).join("");
  form.querySelector(".attachment-count").textContent = attachments.length
    ? `${attachments.length} из ${maxPhotos}` : `До ${maxPhotos} фото`;
  form.querySelector('[data-action="pick-photos"]').disabled = attachments.length === maxPhotos;
}

function addAttachments(input) {
  const form = input.form;
  const files = Array.from(input.files);
  input.value = "";
  if (!files.length) return;
  if (files.length + attachments.length > maxPhotos) {
    showError(form, `К заявке можно прикрепить до ${maxPhotos} фото.`);
    return;
  }
  if (files.some((file) => file.size > maxPhotoBytes)) {
    showError(form, "Размер каждого фото должен быть до 8 МБ.");
    return;
  }
  if (files.some((file) => file.type ? !photoTypes.has(file.type) : !/\.(jpe?g|png|webp)$/i.test(file.name))) {
    showError(form, "Выберите фото в формате JPG, PNG или WebP.");
    return;
  }
  form.querySelector(".error").hidden = true;
  for (const file of files) attachments.push({ file, url: URL.createObjectURL(file) });
  updateAttachments(form);
}

function createView(location) {
  if (!profile.room_id) {
    return `${hero("Новая заявка", location)}
      <section class="panel">${feedback("Комната не назначена", "Обратитесь к коменданту, чтобы подать новую заявку.")}</section>`;
  }
  return `${hero("Новая заявка", location)}
    <form class="panel student-form form" data-form="create">
      <div class="field"><label for="student-category">Категория</label><select id="student-category" name="category" required>
        ${options({ "": "Выберите категорию", ...categories })}
      </select></div>
      <label class="field"><span>Что нужно починить</span>
        <textarea name="description" rows="4" spellcheck="true" maxlength="5000" placeholder="Например, в комнате течёт кран" required></textarea>
      </label>
      <fieldset class="photo-field">
        <legend>Фото поломки <span class="field-hint">Необязательно</span></legend>
        <input id="photo-files" type="file" hidden multiple accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp">
        <div class="attachment-picker">
          <button type="button" class="pick-photos" data-action="pick-photos" aria-label="Добавить фото" aria-describedby="photo-limits">
            <span class="photo-add-icon">${icon("plus")}</span>
            <span class="photo-add-copy"><strong>Добавить фото</strong><small id="photo-limits">JPG, PNG или WebP, до 8 МБ каждое</small></span>
          </button>
          <span class="attachment-count" role="status">До ${maxPhotos} фото</span>
        </div>
        <ul class="attachment-list" aria-label="Прикреплённые фото"></ul>
      </fieldset>
      <div class="error" role="alert" hidden></div>
      <div class="student-form-actions"><button class="btn primary" type="submit">Отправить заявку</button></div>
    </form>`;
}

function render() {
  listing?.abort();
  for (const { url } of attachments.splice(0)) URL.revokeObjectURL(url);
  const current = route();
  if (!profile) {
    app.innerHTML = loginView(current);
    app.setAttribute("aria-busy", "false");
    notice = "";
    return;
  }
  if (!app.querySelector("#content")) app.innerHTML = shell(profile, nav);
  app.setAttribute("aria-busy", "false");
  for (const link of app.querySelectorAll("[data-route]")) {
    if (link.dataset.route === current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const main = app.querySelector("#content");
  const room = profile.room_number ? `Комната ${profile.room_number}` : "Без комнаты";
  const location = `Общежитие №${profile.dormitory_number} · ${room}`;
  if (current === "profile") {
    main.innerHTML = profileView(profile, '<button class="btn primary" type="button" data-action="link">Привязать Telegram</button>');
  } else {
    main.innerHTML = current === "new" ? createView(location) : listView(location);
    if (current === "requests") void loadList();
  }
  window.scrollTo(0, 0);
}

async function loadList() {
  const target = document.querySelector("#student-list");
  if (!target) return;
  listing?.abort();
  const controller = new AbortController();
  listing = controller;
  target.setAttribute("aria-busy", "true");
  target.innerHTML = feedback("Загружаем заявки…");
  try {
    const rows = await request("/requests" + query({ status, offset: page * pageSize, limit: pageSize + 1 }), { signal: controller.signal });
    if (controller.signal.aborted || !target.isConnected) return;
    if (!rows.length && page > 0) {
      page -= 1;
      void loadList();
    } else {
      target.innerHTML = rows.length
        ? `<div class="worker-grid">${rows.slice(0, pageSize).map((item) => workerCard(item, profile)).join("")}</div>${pagination(page, rows.length > pageSize)}`
        : feedback("Заявок пока нет", status ? "Выберите другой статус." : "Нажмите «Новая заявка», чтобы сообщить о проблеме.");
    }
  } catch (error) {
    if (!controller.signal.aborted && target.isConnected) {
      target.innerHTML = feedback("Не удалось загрузить заявки", error.message, true);
    }
  } finally {
    if (listing === controller) target.setAttribute("aria-busy", "false");
  }
}

function openDialog(title) {
  dialogRequest?.abort();
  photos.clear();
  const controller = new AbortController();
  dialogRequest = controller;
  dialog.innerHTML = `<div class="dialog-head">
    <h2 id="dialog-title">${escape(title)}</h2>
    <button class="icon-btn" type="button" data-action="close" aria-label="Закрыть">${icon("close")}</button>
  </div><div class="dialog-body"><p role="status">Загружаем…</p></div>`;
  if (!dialog.open) dialog.showModal();
  return controller;
}

function showDialogResult(controller, content) {
  if (dialog.open && dialogRequest === controller && !controller.signal.aborted) {
    dialog.querySelector(".dialog-body").innerHTML = content;
    return true;
  }
}

async function details(id) {
  const controller = openDialog(`Заявка №${id}`);
  try {
    const item = await request(`/requests/${id}`, { signal: controller.signal });
    if (profile && showDialogResult(controller, requestDetail(item, profile))) photos.render(item.id);
  } catch (error) {
    showDialogResult(controller, `<div class="error" role="alert">${escape(error.message)}</div>`);
  }
}

async function linkTelegram() {
  const controller = openDialog("Привязать Telegram");
  try {
    const result = await request("/telegram/link-code", { method: "POST", signal: controller.signal });
    showDialogResult(controller, `<p>В боте отправьте /link и вставьте код. Код действует до ${formatCodeExpiry(result.expires_at)}.</p>
      <div class="code-display">
        <label class="sr" for="telegram-code">Код привязки</label><input id="telegram-code" value="${escape(result.code)}" readonly>
        <button class="btn primary" type="button" data-action="copy">${icon("copy")} Скопировать код</button>
        <span id="copy-result" role="status"></span>
      </div>`);
  } catch (error) {
    showDialogResult(controller, `<div class="error" role="alert">${escape(error.message)}</div>`);
  }
}

async function copyCode() {
  const input = dialog.querySelector("#telegram-code");
  const result = dialog.querySelector("#copy-result");
  try {
    await navigator.clipboard.writeText(input.value);
    result.textContent = "Код скопирован.";
  } catch {
    input.focus();
    input.select();
    result.textContent = "Код выделен. Скопируйте его вручную.";
  }
}

function enter(current, accessToken) {
  if (current.role !== "resident") throw new Error("Этот кабинет доступен жильцам.");
  profile = current;
  token = accessToken;
  sessionStorage.setItem(session, token);
  setRoute("requests");
}

async function submit(form) {
  const button = form.querySelector('button[type="submit"]');
  if (button.disabled) return;
  button.disabled = true;
  const photoField = form.querySelector(".photo-field");
  if (photoField) photoField.disabled = true;
  form.querySelector(".error").hidden = true;
  const data = new FormData(form);
  const body = Object.fromEntries(data);
  const mode = form.dataset.form;
  try {
    if (mode === "create") {
      for (const { file } of attachments) data.append("photos", file);
      const result = attachments.length
        ? await request("/requests/with-photos", { method: "POST", body: data })
        : await request("/requests", {
          method: "POST", body: { category: body.category, description: body.description },
        });
      if (!profile) return;
      status = "";
      page = 0;
      setRoute("requests");
      showNotice(`Заявка №${result.id} отправлена.`);
    } else if (mode === "set-password") {
      await api("/auth/set-password", { method: "POST", body });
      setRoute("login");
      showNotice("Пароль сохранён. Теперь войдите в кабинет.");
    } else {
      const { access_token } = await api(`/auth/${mode}`, { method: "POST", body });
      enter(await api("/auth/me", { token: access_token }), access_token);
    }
  } catch (error) {
    if (form.isConnected) showError(form, error.message);
  } finally {
    button.disabled = false;
    if (photoField) photoField.disabled = false;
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
  const action = button.dataset.action;
  if (action === "logout") logout();
  else if (action === "skip") {
    event.preventDefault();
    app.querySelector("#content").focus();
  } else if (action === "close") dialog.close();
  else if (action === "detail") void details(Number(button.dataset.id));
  else if (action === "link") void linkTelegram();
  else if (action === "copy") void copyCode();
  else if (action === "pick-photos") button.form.querySelector("#photo-files").click();
  else if (action === "remove-photo") {
    const form = button.form;
    const index = Number(button.dataset.index);
    URL.revokeObjectURL(attachments.splice(index, 1)[0].url);
    form.querySelector(".error").hidden = true;
    updateAttachments(form);
    (form.querySelector(`[data-index="${index}"]`) || form.querySelector('[data-action="pick-photos"]')).focus();
  }
  else if (["refresh", "previous", "next"].includes(action)) {
    if (action === "previous") page -= 1;
    if (action === "next") page += 1;
    void loadList();
  } else if (action === "password") {
    const input = button.parentElement.querySelector("input");
    const reveal = input.type === "password";
    input.type = reveal ? "text" : "password";
    button.setAttribute("aria-pressed", String(reveal));
    button.setAttribute("aria-label", reveal ? "Скрыть пароль" : "Показать пароль");
  }
});

document.addEventListener("change", (event) => {
  if (event.target.id === "photo-files") {
    addAttachments(event.target);
    return;
  }
  if (event.target.id !== "status-filter") return;
  status = event.target.value;
  page = 0;
  void loadList();
});
dialog.addEventListener("close", () => {
  if (!dialog.open) {
    dialogRequest?.abort();
    photos.clear();
  }
});
window.addEventListener("hashchange", async () => {
  render();
  if (!profile) return;
  const currentToken = token;
  try {
    const updated = await request("/auth/me");
    if (token === currentToken && profile && updated.room_id !== profile.room_id) {
      profile = updated;
      render();
    }
  } catch {
    // Keep using the loaded profile if the server is temporarily unavailable.
  }
});

const savedToken = sessionStorage.getItem(session);
if (savedToken && !roomInvitation() && !["#set-password", "#register"].includes(location.hash)) {
  app.innerHTML = feedback("Открываем кабинет…");
  api("/auth/me", { token: savedToken }).then((current) => {
    if (current.role !== "resident") return logout("Войдите с аккаунтом жильца.");
    profile = current;
    token = savedToken;
    render();
  }).catch((error) => logout(error.status === 401 ? "Войдите снова, чтобы продолжить." : error.message));
} else {
  render();
}
