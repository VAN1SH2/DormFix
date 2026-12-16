import { api, query } from "./api.js";
import { createPhotoGallery } from "./photos.js";
import {
  adminForm, adminRow, categories, escape, feedback, formatCodeExpiry, hero, icon,
  login, metricCards, options, pagination, profileView, requestDetail, shell, statuses,
  tableLabels, workerCard,
} from "./views.js";

const role = document.body.dataset.role;
const isWorker = role === "worker";
const app = document.querySelector("#app");
const dialog = document.querySelector("#dialog");
const photos = createPhotoGallery(dialog, request);
const toasts = document.querySelector("#toasts");
const storageKey = `dormfix-${role}-session`;
const pageSize = 20;
const defaultFilters = {
  status: "", userRole: "", activity: "", history: "completed", roomSearch: "", roomSort: "floor_asc", roomFloor: "",
  unassigned: "",
};
const roomSortLabels = {
  floor_asc: "Этаж снизу вверх", floor_desc: "Этаж сверху вниз",
  number_asc: "Номер по возрастанию", number_desc: "Номер по убыванию",
};
let roomSearchTimer = 0;

const nav = isWorker
  ? [["new", "Новые", "inbox"], ["work", "В работе", "clock"], ["history", "История", "history"], ["profile", "Профиль", "profile"]]
  : [["requests", "Заявки", "inbox"], ["users", "Пользователи", "people"], ["rooms", "Комнаты", "door"], ["profile", "Профиль", "profile"]];

const state = {
  token: "",
  profile: null,
  route: null,
  page: 0,
  filters: { ...defaultFilters },
  roomFloors: [],
  floorRequest: null,
  listRequest: null,
  countsRequest: null,
  dialogVersion: 0,
  toastTimer: 0,
  pendingClaims: new Set(),
};

function showLogin(message = "") {
  clearTimeout(roomSearchTimer);
  state.floorRequest?.abort();
  state.listRequest?.abort();
  state.countsRequest?.abort();
  if (dialog.open) dialog.close();
  state.dialogVersion += 1;
  state.token = "";
  state.profile = null;
  state.route = null;
  state.page = 0;
  state.filters = { ...defaultFilters };
  state.roomFloors = [];
  sessionStorage.removeItem(storageKey);
  app.innerHTML = login(role, message);
  app.setAttribute("aria-busy", "false");
}

function enter(profile, token) {
  if (profile.role !== role) {
    throw new Error(isWorker ? "Этот кабинет доступен мастерам." : "Этот кабинет доступен комендантам.");
  }
  state.profile = profile;
  state.token = token;
  sessionStorage.setItem(storageKey, token);
  app.innerHTML = shell(profile, nav);
  app.setAttribute("aria-busy", "false");
  renderRoute();
}

async function request(path, options = {}) {
  const token = state.token;
  try {
    return await api(path, { ...options, token });
  } catch (error) {
    if (error.status === 401 && token && token === state.token) {
      showLogin("Войдите снова, чтобы продолжить.");
    }
    throw error;
  }
}

function toast(message, error = false) {
  clearTimeout(state.toastTimer);
  toasts.innerHTML = `<div class="toast${error ? " error-toast" : ""}">${escape(message)}</div>`;
  state.toastTimer = setTimeout(() => { toasts.textContent = ""; }, 4200);
}

function showError(scope, message) {
  const region = scope.querySelector(".error");
  if (region) {
    region.textContent = message;
    region.hidden = false;
  }
}

function tokenNotice() {
  const token = sessionStorage.getItem(storageKey);
  if (!token) {
    showLogin();
    return;
  }
  app.innerHTML = feedback("Открываем кабинет…");
  api("/auth/me", { token }).then((profile) => enter(profile, token)).catch((error) => {
    showLogin(error.status === 401 ? "Войдите снова, чтобы продолжить." : error.message);
  });
}

function chooseRoute() {
  const current = location.hash.slice(1);
  return nav.some(([id]) => id === current) ? current : nav[0][0];
}

function renderRoute() {
  if (!state.profile) return;
  const route = chooseRoute();
  if (state.route === route) return;
  state.route = route;
  state.page = 0;
  state.listRequest?.abort();
  state.countsRequest?.abort();
  for (const item of app.querySelectorAll("[data-route]")) {
    if (item.dataset.route === route) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  const content = document.querySelector("#content");
  content.innerHTML = route === "profile" ? profileView(state.profile) : isWorker ? workerPage(route) : adminPage(route);
  if (route !== "profile") refresh();
  window.scrollTo(0, 0);
}

function refreshButton(heroButton = false) {
  return `<button class="btn ${heroButton ? "hero-button" : "secondary"}" type="button" data-action="refresh">${icon("refresh")} Обновить</button>`;
}

function workerPage(route) {
  const profile = state.profile;
  const titles = {
    new: ["Новые заявки", "Доступные по вашей специализации"],
    work: ["В работе", "Заявки, закреплённые за вами"],
    history: ["История работ", "Закрытые и отменённые заявки"],
  };
  const [title, listTitle] = titles[route];
  const location = `Общежитие №${profile.dormitory_number} · ${categories[profile.specialization] || "Мастер"}`;
  const history = route === "history" ? `<div class="toolbar"><select aria-label="Статус" data-filter="history">${options({ completed: statuses.completed, cancelled: statuses.cancelled }, state.filters.history)}</select></div>` : "";
  return `${hero(title, location, refreshButton(true))}
    <section class="worker-list" aria-labelledby="list-title">
      <div class="section-head"><h2 id="list-title">${listTitle}</h2>${history}</div>
      <div id="list"></div>
    </section>`;
}

function adminPage(route) {
  const dormitory = `Общежитие №${state.profile.dormitory_number}`;
  const add = (type, title) => `<button class="btn hero-button" type="button" data-action="${type}">${icon("plus")} ${title}</button>`;
  let header;
  let title;
  let controls = "";
  let metrics = "";
  if (route === "requests") {
    header = hero("Заявки", dormitory, refreshButton(true));
    title = "Список заявок";
    metrics = `<section id="metrics" class="metrics" aria-label="Заявки по статусам">${metricCards({}, state.filters.status)}</section>`;
    controls = `<div class="toolbar">
      <select aria-label="Статус заявки" data-filter="status">${options({ "": "Все статусы", ...statuses }, state.filters.status)}</select>
      <form class="find" data-form="search"><label><span class="sr">Номер заявки</span><input name="id" type="text" inputmode="numeric" pattern="[1-9][0-9]{0,9}" maxlength="10" placeholder="Номер заявки" required></label>
        <button class="icon-btn" aria-label="Найти заявку" type="submit">${icon("search")}</button>
      </form>
    </div>`;
  } else if (route === "users") {
    header = hero("Пользователи", dormitory, add("worker", "Добавить мастера"));
    title = "Пользователи общежития";
    controls = `<div class="toolbar">
      <select aria-label="Роль" data-filter="userRole">${options({ "": "Все роли", resident: "Жильцы", worker: "Мастера", commandant: "Коменданты" }, state.filters.userRole)}</select>
      <select aria-label="Активность" data-filter="activity">${options({ "": "Любая активность", true: "Активные", false: "Отключённые" }, state.filters.activity)}</select>
      <select aria-label="Привязка комнаты" data-filter="unassigned">${options({ "": "Любая привязка комнаты", true: "Жильцы без комнаты" }, state.filters.unassigned)}</select>
      ${refreshButton()}
    </div>`;
  } else {
    header = hero("Комнаты", dormitory, add("room", "Добавить комнату"));
    title = "Комнаты общежития";
    controls = `<div class="toolbar rooms-toolbar">
      <label class="room-search">${icon("search")}<span class="sr">Поиск по номеру комнаты</span>
        <input id="room-search" type="search" value="${escape(state.filters.roomSearch)}" maxlength="10" placeholder="Поиск по номеру" spellcheck="false" autocapitalize="off">
      </label>
      <select aria-label="Этаж" data-filter="roomFloor">${roomFloorOptions()}</select>
      <select aria-label="Сортировка комнат" data-filter="roomSort">${options(roomSortLabels, state.filters.roomSort)}</select>
      <button class="btn secondary" type="button" data-action="unassigned-users">Жильцы без комнаты</button>
      ${refreshButton()}
    </div>`;
  }
  return `${header}${metrics}
    <section class="panel" aria-labelledby="list-title">
      <div class="panel-head"><h2 id="list-title">${title}</h2>${controls}</div>
      <div id="list"></div>
    </section>`;
}

function listEndpoint(route, page) {
  const paging = { limit: pageSize + 1, offset: page * pageSize };
  if (route === "rooms") {
    return "/rooms" + query({
      ...paging, search: state.filters.roomSearch, sort: state.filters.roomSort,
      floor: state.filters.roomFloor, include_residents: true,
    });
  }
  if (route === "users") return "/users" + query({
    ...paging, role: state.filters.userRole, is_active: state.filters.activity, unassigned: state.filters.unassigned,
  });
  const status = { new: "created", work: "in_progress", history: state.filters.history, requests: state.filters.status }[route];
  return "/requests" + query({ ...paging, status });
}

function emptyMessage(route) {
  if (route === "rooms" && (state.filters.roomSearch || state.filters.roomFloor)) {
    return ["Комнаты не найдены", "Проверьте номер или выберите другой этаж."];
  }
  const texts = {
    requests: ["Заявок пока нет", state.filters.status ? "Попробуйте выбрать другой статус." : "Заявки жильцов появятся здесь."],
    users: ["Пользователи не найдены", "Измените фильтры или добавьте мастера."],
    rooms: ["Комнат пока нет", "Добавьте комнату, чтобы выдавать приглашения жильцам."],
    new: ["Новых заявок пока нет", "Здесь появятся заявки по вашей специализации."],
    work: ["Нет заявок в работе", "Взятые вами заявки появятся здесь."],
    history: ["Ничего не найдено", "Выберите другой статус или проверьте позже."],
  };
  return texts[route];
}

function roomFloorOptions() {
  return '<option value="">Все этажи</option>' + state.roomFloors.map((floor) =>
    `<option value="${floor}"${String(floor) === state.filters.roomFloor ? " selected" : ""}>${floor}-й этаж</option>`
  ).join("");
}

async function loadRoomFloors() {
  const select = app.querySelector('[data-filter="roomFloor"]');
  if (!select) return;
  state.floorRequest?.abort();
  const controller = new AbortController();
  state.floorRequest = controller;
  try {
    const floors = await request("/rooms/floors", { signal: controller.signal });
    if (controller.signal.aborted || !select.isConnected) return;
    state.roomFloors = floors;
    const floorRemoved = state.filters.roomFloor && !floors.includes(Number(state.filters.roomFloor));
    if (floorRemoved) state.filters.roomFloor = "";
    select.innerHTML = roomFloorOptions();
    if (floorRemoved) void loadList();
  } catch {
    if (!controller.signal.aborted && select.isConnected && !state.roomFloors.length) {
      select.innerHTML = '<option value="">Этажи недоступны</option>';
    }
  }
}

function roomRows(entries) {
  let previousFloor;
  return entries.map((item) => {
    const match = /^([0-9]+)-[0-9]+$/.exec(item.room_number);
    const floor = match ? Number(match[1]) : null;
    const heading = floor !== previousFloor
      ? `<h3 class="room-floor-heading">${floor === null ? "Без указанного этажа" : `${floor}-й этаж`}</h3>` : "";
    previousFloor = floor;
    return heading + adminRow(item, "rooms");
  }).join("");
}

async function loadList() {
  clearTimeout(roomSearchTimer);
  const element = document.querySelector("#list");
  if (!element) return;
  state.listRequest?.abort();
  const controller = new AbortController();
  state.listRequest = controller;
  const { route, page } = state;
  element.setAttribute("aria-busy", "true");
  element.innerHTML = feedback("Загружаем…");
  try {
    const rows = await request(listEndpoint(route, page), { signal: controller.signal });
    if (controller.signal.aborted || !element.isConnected) return;
    if (!rows.length && page > 0) {
      state.page -= 1;
      await loadList();
      return;
    }
    const entries = rows.slice(0, pageSize);
    const suffix = pagination(page, rows.length > pageSize);
    if (!entries.length) {
      element.innerHTML = feedback(...emptyMessage(route));
    } else if (isWorker) {
      element.innerHTML = `<div class="worker-grid">${entries.map((item) => workerCard(item, state.profile)).join("")}</div>${suffix}`;
    } else {
      const rows = route === "rooms" && state.filters.roomSort.startsWith("floor_")
        ? roomRows(entries)
        : entries.map((item) => adminRow(item, route)).join("");
      element.innerHTML = `<div class="data-table ${route}-table">${tableLabels(route)}${rows}</div>${suffix}`;
    }
  } catch (error) {
    if (!controller.signal.aborted && element.isConnected) {
      element.innerHTML = feedback("Не удалось загрузить данные", error.message, true);
    }
  } finally {
    if (state.listRequest === controller) element.setAttribute("aria-busy", "false");
  }
}

async function loadCounts() {
  const element = document.querySelector("#metrics");
  if (!element) return;
  state.countsRequest?.abort();
  const controller = new AbortController();
  state.countsRequest = controller;
  const values = await Promise.all(Object.keys(statuses).map(async (status) => {
    try {
      const rows = await request("/requests" + query({ status, limit: 100 }), { signal: controller.signal });
      return [status, rows.length === 100 ? "100+" : rows.length];
    } catch {
      return [status, null];
    }
  }));
  if (!controller.signal.aborted && element.isConnected) {
    const counts = Object.fromEntries(values);
    for (const button of element.querySelectorAll("[data-value]")) {
      button.querySelector("strong").textContent = counts[button.dataset.value] ?? "—";
    }
  }
}

function refresh() {
  void loadList();
  if (state.route === "rooms") void loadRoomFloors();
  void loadCounts();
}

function setFilter(filter, value) {
  state.filters[filter] = value;
  state.page = 0;
  for (const button of app.querySelectorAll(".metric")) {
    button.setAttribute("aria-pressed", String(button.dataset.value === state.filters.status));
  }
  const select = app.querySelector(`[data-filter="${filter}"]`);
  if (select) select.value = value;
  void loadList();
}

function openDialog(title, body) {
  photos.clear();
  const version = ++state.dialogVersion;
  dialog.innerHTML = `<div class="dialog-head">
    <h2 id="dialog-title">${escape(title)}</h2>
    <button class="icon-btn" type="button" data-action="close" aria-label="Закрыть">${icon("close")}</button>
  </div><div class="dialog-body">${body}</div>`;
  if (!dialog.open) dialog.showModal();
  else dialog.querySelector('[data-action="close"]').focus();
  dialog.scrollTop = 0;
  return version;
}

function updateDialog(version, body) {
  if (dialog.open && version === state.dialogVersion) {
    dialog.querySelector(".dialog-body").innerHTML = body;
    return true;
  }
}

async function details(id) {
  const version = openDialog(`Заявка №${id}`, '<p role="status">Загружаем заявку…</p>');
  try {
    const result = await request(`/requests/${id}`);
    if (state.profile && updateDialog(version, requestDetail(result, state.profile))) photos.render(result.id);
  } catch (error) {
    updateDialog(version, `<div class="error" role="alert">${escape(error.message)}</div>`);
  }
}

function confirm(kind, id, name, active) {
  const options = {
    complete: ["Завершить работу?", `Заявка №${id} перейдёт в статус «Выполнена».`, "Завершить работу", "primary"],
    cancel: ["Отменить заявку?", `Заявка №${id} будет закрыта со статусом «Отменена».`, "Отменить заявку", "danger"],
    activity: [active ? "Отключить аккаунт?" : "Включить аккаунт?", name, active ? "Отключить" : "Включить", active ? "danger" : "primary"],
  };
  const [title, message, label, variant] = options[kind];
  openDialog(title, `<p>${escape(message)}</p>
    <div class="error" role="alert" hidden></div>
    <form data-form="confirm" data-kind="${kind}" data-id="${id}" data-active="${active}">
      <div class="dialog-actions">
        <button class="btn secondary" type="button" data-action="close">Назад</button>
        <button class="btn ${variant}" type="submit">${label}</button>
      </div>
    </form>`);
}

function changeResidentRoom({ action, id, name, room, roomId }) {
  const remove = action === "remove-resident";
  const title = remove ? "Убрать жильца из комнаты?" : roomId ? "Переместить жильца" : "Назначить комнату";
  openDialog(title, `<p><strong>${escape(name)}</strong>${room ? ` · Комната ${escape(room)}` : ""}</p>
    ${remove ? "<p>Жилец будет в списке «Жильцы без комнаты». Ранее созданные заявки останутся доступны.</p>" : ""}
    <form class="form" data-form="resident-room" data-id="${escape(id)}" data-room-id="${escape(roomId || "")}">
      ${remove ? "" : '<label class="field"><span>Номер новой комнаты</span><input name="room_number" type="text" maxlength="10" placeholder="Например, 2-01" required></label>'}
      <div class="error" role="alert" hidden></div>
      <div class="dialog-actions">
        <button class="btn secondary" type="button" data-action="close">Назад</button>
        <button class="btn ${remove ? "danger" : "primary"}" type="submit">${remove ? "Убрать из комнаты" : roomId ? "Переместить" : "Назначить комнату"}</button>
      </div>
    </form>`);
}

async function claim(id, button) {
  if (state.pendingClaims.has(id)) return;
  state.pendingClaims.add(id);
  button.disabled = true;
  const inDialog = dialog.contains(button);
  const version = state.dialogVersion;
  try {
    const result = await request(`/requests/${id}/claim`, { method: "POST" });
    if (!state.profile) return;
    if (inDialog && updateDialog(version, requestDetail(result, state.profile))) photos.render(result.id);
    toast(`Заявка №${id} взята в работу.`);
    refresh();
  } catch (error) {
    if (!state.profile) return;
    if (inDialog && version === state.dialogVersion) showError(dialog, error.message);
    else toast(error.message, true);
    if (error.status === 409) refresh();
  } finally {
    state.pendingClaims.delete(id);
    button.disabled = false;
  }
}

async function invite(id, room) {
  const version = openDialog(`QR для комнаты ${room}`, `<p role="status">Готовим приглашение…</p>`);
  try {
    const { default: qrcode } = await import("./vendor/qrcode.js");
    if (!dialog.open || version !== state.dialogVersion) return;
    const result = await request("/auth/registration-codes", { method: "POST", body: { room_id: id } });
    const link = new URL("/student/", location.origin);
    link.hash = `register/${result.code}`;
    const qr = qrcode(0, "M");
    qr.addData(link.href);
    qr.make();
    updateDialog(version, `<p>Жилец может отсканировать QR камерой телефона или открыть ссылку. Приглашение одноразовое, действует до ${formatCodeExpiry(result.expires_at)}.</p>
      <div class="invite-qr" role="img" aria-label="QR-код регистрации">${qr.createSvgTag({ cellSize: 6, margin: 24, scalable: true })}</div>
      <div class="code-display"><label class="sr" for="invite-link">Ссылка для регистрации</label>
      <input id="invite-link" type="url" value="${escape(link.href)}" readonly>
      <button type="button" class="btn primary" data-action="copy">${icon("copy")} Скопировать ссылку</button><span id="copy-result" role="status"></span></div>`);
  } catch (error) {
    updateDialog(version, `<div class="error" role="alert">${escape(error.message)}</div>`);
  }
}

async function copyInvite() {
  const input = dialog.querySelector("#invite-link");
  const result = dialog.querySelector("#copy-result");
  try {
    await navigator.clipboard.writeText(input.value);
    result.textContent = "Ссылка скопирована.";
  } catch {
    input.focus();
    input.select();
    result.textContent = "Ссылка выделена. Скопируйте её вручную.";
  }
}

function togglePassword(button) {
  const input = button.parentElement.querySelector("input");
  const showing = input.type === "password";
  input.type = showing ? "text" : "password";
  button.setAttribute("aria-pressed", String(showing));
  button.setAttribute("aria-label", showing ? "Скрыть пароль" : "Показать пароль");
}

document.addEventListener("click", (event) => {
  const control = event.target.closest("[data-action]");
  if (!control) return;
  const { action, value, name, active, room } = control.dataset;
  const id = Number(control.dataset.id);
  if (action === "password") togglePassword(control);
  else if (action === "skip") {
    event.preventDefault();
    document.querySelector("#content")?.focus();
  } else if (action === "logout") showLogin();
  else if (action === "refresh") refresh();
  else if (action === "filter") setFilter("status", state.filters.status === value ? "" : value);
  else if (action === "next" || action === "previous") {
    state.page += action === "next" ? 1 : -1;
    void loadList();
  } else if (action === "detail") void details(id);
  else if (action === "close") dialog.close();
  else if (action === "room" || action === "worker") {
    openDialog(action === "room" ? "Добавить комнату" : "Добавить мастера", adminForm(action));
  } else if (action === "invite") void invite(id, room);
  else if (action === "move-resident" || action === "remove-resident") changeResidentRoom(control.dataset);
  else if (action === "unassigned-users") {
    state.filters.unassigned = "true";
    state.filters.userRole = "";
    state.filters.activity = "";
    location.hash = "users";
  }
  else if (action === "copy") void copyInvite();
  else if (action === "claim") void claim(id, control);
  else if (["complete", "cancel", "activity"].includes(action)) confirm(action, id, name, active === "true");
});

document.addEventListener("change", (event) => {
  const { filter } = event.target.dataset;
  if (filter) setFilter(filter, event.target.value);
});

document.addEventListener("input", (event) => {
  if (event.target.id !== "room-search") return;
  const search = event.target.value.trim();
  if (search === state.filters.roomSearch) return;
  state.filters.roomSearch = search;
  state.page = 0;
  state.listRequest?.abort();
  clearTimeout(roomSearchTimer);
  roomSearchTimer = setTimeout(() => { if (state.route === "rooms") void loadList(); }, 250);
});

async function submitForm(form) {
  const mode = form.dataset.form;
  const button = form.querySelector('button[type="submit"]');
  if (button.disabled) return;
  const body = Object.fromEntries(new FormData(form));
  const version = state.dialogVersion;
  button.disabled = true;
  const alert = form.querySelector(".error");
  if (alert) alert.hidden = true;

  try {
    if (mode === "login") {
      const result = await api("/auth/login", { method: "POST", body });
      const profile = await api("/auth/me", { token: result.access_token });
      enter(profile, result.access_token);
    } else if (mode === "search") {
      void details(Number(body.id));
    } else {
      let message;
      if (mode === "room" || mode === "worker") {
        await request(mode === "room" ? "/rooms" : "/users/workers", { method: "POST", body });
        message = mode === "room" ? "Комната добавлена." : "Мастер добавлен.";
      } else if (mode === "resident-room") {
        const { id, roomId } = form.dataset;
        const result = await request(`/users/${id}/room`, {
          method: "PATCH",
          body: { expected_room_id: Number(roomId) || null, room_number: body.room_number?.trim() ?? null },
        });
        message = result.room_number == null ? "Жилец убран из комнаты." : `Жильцу назначена комната ${result.room_number}.`;
      } else if (mode === "confirm") {
        const { kind, id, active } = form.dataset;
        if (kind === "activity") {
          const enabled = active !== "true";
          await request(`/users/${id}/active`, { method: "PATCH", body: { is_active: enabled } });
          message = enabled ? "Аккаунт включён." : "Аккаунт отключён.";
        } else {
          await request(`/requests/${id}/${kind}`, { method: "POST" });
          message = kind === "complete" ? `Заявка №${id} выполнена.` : `Заявка №${id} отменена.`;
        }
      }
      if (!state.profile) return;
      if (version === state.dialogVersion && dialog.open) dialog.close();
      toast(message);
      refresh();
    }
  } catch (error) {
    if (form.isConnected) showError(mode === "confirm" ? dialog : form, error.message);
    if (error.status === 409 && ["confirm", "resident-room"].includes(mode)) refresh();
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("submit", (event) => {
  if (!event.target.dataset.form) return;
  event.preventDefault();
  void submitForm(event.target);
});

dialog.addEventListener("close", () => {
  if (!dialog.open) {
    state.dialogVersion += 1;
    photos.clear();
  }
});
window.addEventListener("hashchange", renderRoute);
tokenNotice();
