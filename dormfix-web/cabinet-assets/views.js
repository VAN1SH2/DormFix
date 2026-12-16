const drawings = {
  building: '<path d="M3 21h18M6 21V7l6-4 6 4v14M9 10h.01M15 10h.01M9 14h.01M15 14h.01M10 21v-3h4v3"/>',
  inbox: '<path d="M20 5H4L2 14v5a1 1 0 0 0 1 1h18a1 1 0 0 0 1-1v-5l-2-9Z"/><path d="M2 14h6l2 3h4l2-3h6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  left: '<path d="m15 6-6 6 6 6"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  expand: '<path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/>',
  history: '<path d="M3 11a9 9 0 1 1 3 8M3 5v6h6m3-4v5l2 2"/>',
  people: '<path d="M16 21v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2m14-12a3 3 0 0 1 0 6m4 6v-2a4 4 0 0 0-2-3"/><circle cx="9.5" cy="7.5" r="3.5"/>',
  door: '<path d="M4 21h16M7 21V5a2 2 0 0 1 2-2h8v18m-3-9h.01"/>',
  profile: '<circle cx="12" cy="7.5" r="3.5"/><path d="M5 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2"/>',
  logout: '<path d="M10 17l5-5-5-5m5 5H3m9-9h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 5 5"/>',
  refresh: '<path d="M20 5v5h-5M4 19v-5h5m10-4a7 7 0 0 0-12-4L4 9m1 5a7 7 0 0 0 12 4l3-3"/>',
  tool: '<path d="M14 6a5 5 0 0 0-6 6l-5 5a2.1 2.1 0 0 0 3 3l5-5a5 5 0 0 0 6-6l-3 3-3-3 3-3Z"/>',
  water: '<path d="M12 3s-6 6.2-6 11a6 6 0 0 0 12 0c0-4.8-6-11-6-11Z"/><path d="M9 15a3 3 0 0 0 2 2"/>',
  electric: '<path d="m13 2-8 12h6l-1 8 9-12h-6l1-8Z"/>',
  eye: '<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z"/><circle cx="12" cy="12" r="2.5"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
};

export const statuses = { created: "Новые", in_progress: "В работе", completed: "Выполненные", cancelled: "Отменённые" };
const statusLabel = { created: "Новая", in_progress: "В работе", completed: "Выполнена", cancelled: "Отменена" };
export const categories = { plumber: "Сантехника", electrician: "Электрика", carpenter: "Столярные работы" };
export const roles = { resident: "Жилец", worker: "Мастер", commandant: "Комендант", superadmin: "Главный администратор" };
const cabinetTitles = { resident: "Кабинет жильца", worker: "Кабинет мастера", commandant: "Кабинет коменданта", superadmin: "Главный администратор" };
const categoryIcon = { plumber: "water", electrician: "electric", carpenter: "tool" };
const statusIcons = { created: "inbox", in_progress: "clock", completed: "check", cancelled: "close" };
const localeDate = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "short" });
const compactDate = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short" });

export function escape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

export function icon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${drawings[name] || drawings.tool}</svg>`;
}

function date(value, dateFormat = localeDate) {
  if (!value) return "—";
  const time = new Date(value);
  return Number.isNaN(time.getTime()) ? "—" : dateFormat.format(time);
}

export function formatCodeExpiry(value) {
  return date(value);
}

export function brand(mobile = false) {
  return `<div class="brand${mobile ? " mobile-brand" : ""}">
    <span class="brand-mark">${icon("building")}</span>
    <span><span class="brand-name">DormFix</span><span class="brand-note">Общежития СФУ</span></span>
  </div>`;
}

export function login(role, notice = "") {
  const worker = role === "worker";
  const title = cabinetTitles[role];
  const otherRole = role === "commandant" ? "worker" : "commandant";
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
        <div class="auth-kicker">${icon(worker ? "tool" : "building")} Вход в DormFix</div>
        <h1>${title}</h1>
        <p>Введите данные аккаунта, выданного для сервиса заявок.</p>
        <form class="form" data-form="login">
          <label class="field"><span>Телефон</span><input name="login" type="tel" inputmode="tel" autocomplete="username" placeholder="+7 900 000-00-00" maxlength="254" required></label>
          <div class="field"><label for="login-password">Пароль</label><span class="password-field"><input id="login-password" name="password" type="password" autocomplete="current-password" maxlength="1024" required>
            <button class="icon-btn" type="button" data-action="password" aria-pressed="false" aria-label="Показать пароль">${icon("eye")}</button></span></div>
          <div class="error" role="alert" ${notice ? "" : "hidden"}>${escape(notice)}</div>
          <button class="btn primary" type="submit">Войти</button>
        </form>
        <div class="auth-other"><a href="../${otherRole}/">${cabinetTitles[otherRole]}</a></div>
      </div>
    </div>
  </main>`;
}

function initials(name) {
  return name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase() || "Д";
}

export function shell(profile, nav) {
  const role = profile.role;
  const name = cabinetTitles[role];
  const links = (menu) => menu.map(([id, label, symbol]) => `<a class="nav-link" data-route="${id}" href="#${id}">${icon(symbol)}<span>${label}</span></a>`).join("");
  return `<a class="skip" href="#content" data-action="skip">К содержимому</a>
    <div class="layout">
      <aside class="sidebar">
        ${brand()}
        <nav class="side-nav" aria-label="Разделы кабинета">${links(nav.slice(0, -1))}</nav>
        <div class="side-foot">
          <div class="side-rule"></div>
          ${links(nav.slice(-1))}
          <button class="nav-link" data-action="logout" type="button">${icon("logout")} Выйти</button>
        </div>
      </aside>
      <div class="work-area">
        <header class="topbar">
          <div class="top-context">${icon("building")} ${name}${profile.dormitory_number ? ` <span aria-hidden="true">/</span> Общежитие №${escape(profile.dormitory_number)}` : ""}</div>
          ${brand(true)}
          <a class="account" href="#profile" data-route="profile" aria-label="Профиль">
            <span class="avatar" aria-hidden="true">${escape(initials(profile.full_name))}</span>
            <span class="account-name">${escape(profile.full_name)}</span>
          </a>
        </header>
        <main id="content" tabindex="-1" class="main"></main>
      </div>
      <nav class="mobile-nav" aria-label="Разделы кабинета">${links(nav)}</nav>
    </div>`;
}

export function hero(title, description, action = "") {
  return `<header class="hero"><div><h1>${title}</h1><p>${escape(description)}</p></div>${action}</header>`;
}

export function profileView(person, action = "") {
  return `${hero("Профиль", "Данные аккаунта")}
    <section class="panel profile">
      <header class="profile-intro"><span class="avatar" aria-hidden="true">${escape(initials(person.full_name))}</span><div><h2>${escape(person.full_name)}</h2><p>${roles[person.role]}</p></div></header>
      <dl class="facts">
        ${person.dormitory_number ? `<div><dt>Общежитие</dt><dd>№ ${escape(person.dormitory_number)}</dd></div>` : ""}
        ${person.room_number ? `<div><dt>Комната</dt><dd>${escape(person.room_number)}</dd></div>` : ""}
        ${person.specialization ? `<div><dt>Специализация</dt><dd>${categories[person.specialization]}</dd></div>` : ""}
      </dl>
      <div class="profile-actions">${action}<button class="btn secondary" type="button" data-action="logout">${icon("logout")} Выйти из кабинета</button></div>
    </section>`;
}

export function metricCards(counts, filter) {
  return Object.entries(statuses).map(([status, label]) => `<button type="button" class="metric" data-action="filter" data-value="${status}" aria-pressed="${filter === status}">
    <span class="metric-symbol ${status}">${icon(statusIcons[status])}</span>
    <span><strong>${counts[status] ?? "—"}</strong><span class="metric-label">${label}</span></span>
  </button>`).join("");
}

export function options(labels, selected = "") {
  return Object.entries(labels).map(([value, label]) => `<option value="${escape(value)}"${value === selected ? " selected" : ""}>${escape(label)}</option>`).join("");
}

export function badge(status) {
  return `<span class="badge ${escape(status)}">${escape(statusLabel[status] || status)}</span>`;
}

function action(label, name, id, variant = "secondary", extra = "") {
  return `<button type="button" class="btn ${variant}" data-action="${name}" data-id="${escape(id)}" ${extra}>${label}</button>`;
}

export function requestAction(item, profile) {
  if (profile.role === "commandant" && ["created", "in_progress"].includes(item.status)) {
    return action("Отменить заявку", "cancel", item.id, "danger");
  }
  if (profile.role === "worker" && item.status === "created" && item.worker_id == null) {
    return action("Взять в работу", "claim", item.id, "primary");
  }
  if (profile.role === "worker" && item.status === "in_progress" && item.worker_id === profile.id) {
    return action("Завершить работу", "complete", item.id, "primary");
  }
  return "";
}

export function workerCard(item, profile) {
  return `<article class="worker-card">
    <div class="worker-card-head"><span>№${item.id} · ${date(item.created_at, compactDate)}</span>${badge(item.status)}</div>
    <div class="item-main">
      <span class="category-icon">${icon(categoryIcon[item.category])}</span>
      <div><h3>Комната ${escape(item.room_number)}</h3><p>${categories[item.category] || escape(item.category)}</p></div>
    </div>
    <p class="desc">${escape(item.description)}</p>
    <footer>${action("Подробнее", "detail", item.id)}${requestAction(item, profile)}</footer>
  </article>`;
}

export function adminRow(item, route) {
  if (route === "rooms") {
    const residents = item.residents?.length
      ? `<ul class="room-residents" aria-label="Жильцы">${item.residents.map((resident) => {
        const data = `data-name="${escape(resident.full_name)}" data-room="${escape(item.room_number)}" data-room-id="${escape(item.id)}"`;
        return `<li><span>${escape(resident.full_name)}${resident.is_active ? "" : " <small>Доступ отключён</small>"}</span>
          <div class="resident-room-actions">
            ${action("Переместить", "move-resident", resident.id, "secondary", data)}
            ${action("Убрать из комнаты", "remove-resident", resident.id, "secondary", data)}
          </div></li>`;
      }).join("")}</ul>`
      : item.residents ? '<p class="room-residents">Нет зарегистрированных жильцов</p>' : "";
    return `<div class="item-row"><div class="item-main"><span class="category-icon">${icon("door")}</span><strong>Комната ${escape(item.room_number)}</strong></div>
      <div class="row-action">${action("Выдать QR", "invite", item.id, "secondary", `data-room="${escape(item.room_number)}"`)}</div>
      ${residents}</div>`;
  }
  if (route === "users") {
    const unassigned = item.role === "resident" && item.room_id == null;
    const location = unassigned ? "Без комнаты"
      : item.room_number ? `Комната ${escape(item.room_number)}` : categories[item.specialization] || "—";
    return `<div class="item-row"><div class="item-main"><span class="avatar" aria-hidden="true">${escape(initials(item.full_name))}</span><div><strong>${escape(item.full_name)}</strong></div></div>
      <div class="row-cell">${roles[item.role] || escape(item.role)}</div><div class="row-cell">${location}</div>
      <span class="row-status badge ${item.is_active ? "completed" : "cancelled"}">${item.is_active ? "Активен" : "Отключён"}</span>
      <div class="row-action user-actions">
        ${unassigned ? action("Назначить комнату", "move-resident", item.id, "secondary", `data-name="${escape(item.full_name)}"`) : ""}
        ${item.role === "commandant" ? "" : action(item.is_active ? "Отключить" : "Включить", "activity", item.id, "secondary", `data-active="${item.is_active}" data-name="${escape(item.full_name)}"`)}
      </div></div>`;
  }

  return `<div class="item-row">
    <div class="item-main"><span class="category-icon">${icon(categoryIcon[item.category])}</span><div><strong>№${item.id} · ${categories[item.category] || escape(item.category)}</strong><p class="truncate">${escape(item.description)}</p></div></div>
    <div class="row-cell"><span class="mobile-label">Комната </span>${escape(item.room_number)}</div>
    <div class="row-status">${badge(item.status)}</div>
    <div class="row-cell">${date(item.created_at, compactDate)}</div>
    <div class="row-action">${action("Подробнее", "detail", item.id)}</div>
  </div>`;
}

export function tableLabels(route) {
  const columns = {
    requests: ["Заявка", "Комната", "Статус", "Создана", ""],
    users: ["Пользователь", "Роль", "Кабинет / комната", "Доступ", ""],
    rooms: ["Комната", ""],
  };
  return `<div class="table-labels" aria-hidden="true">${columns[route].map((label) => `<span>${label}</span>`).join("")}</div>`;
}

export function feedback(title, message = "", retry = false) {
  return `<div class="list-feedback" role="status">
    <span class="metric-symbol">${icon(retry ? "refresh" : "inbox")}</span>
    <h3>${escape(title)}</h3>
    ${message ? `<p>${escape(message)}</p>` : ""}
    ${retry ? `<button class="btn secondary" type="button" data-action="refresh">Повторить</button>` : ""}
  </div>`;
}

export function pagination(page, hasNext) {
  if (page === 0 && !hasNext) return "";
  return `<div class="pager" aria-label="Страницы списка">
    <span>Страница ${page + 1}</span>
    <button class="btn secondary" type="button" data-action="previous" ${page === 0 ? "disabled" : ""}>Назад</button>
    <button class="btn secondary" type="button" data-action="next" ${hasNext ? "" : "disabled"}>Далее</button>
  </div>`;
}

function eventText(event) {
  if (event.event_type === "created") return "Заявка создана";
  if (event.event_type === "worker_changed") return event.new_worker_id ? `Назначен мастер №${event.new_worker_id}` : "Исполнитель изменён";
  if (event.event_type === "status_changed") return `${statusLabel[event.old_status] || "Статус"} → ${statusLabel[event.new_status] || "Изменён"}`;
  return "Заявка обновлена";
}

export function requestDetail(info, profile) {
  return `${badge(info.status)}
    <dl class="detail-facts">
      <div><dt>Комната</dt><dd>${escape(info.room_number)}</dd></div>
      <div><dt>Общежитие</dt><dd>№ ${escape(info.dormitory_number)}</dd></div>
      <div><dt>Категория</dt><dd>${categories[info.category] || escape(info.category)}</dd></div>
      <div><dt>Создана</dt><dd>${date(info.created_at)}</dd></div>
      ${info.worker_id ? `<div><dt>Мастер</dt><dd>${info.worker_id === profile.id && profile.role === "worker" ? "Вы" : `№${info.worker_id}`}</dd></div>` : ""}
      ${info.closed_at ? `<div><dt>Закрыта</dt><dd>${date(info.closed_at)}</dd></div>` : ""}
    </dl>
    <h3>Описание</h3><p class="detail-description">${escape(info.description)}</p>
    ${info.photos?.length ? `<section aria-labelledby="request-photos-title">
      <h3 id="request-photos-title">Фото поломки</h3>
      <ul class="request-photos">${info.photos.map((photo) =>
        `<li data-photo-id="${escape(photo.id)}">Загружаем фото…</li>`
      ).join("")}</ul>
    </section>` : ""}
    <h3>История</h3>
    ${info.history.length ? `<ol class="timeline">${info.history.map((event) => `<li><span>${eventText(event)}</span><time datetime="${escape(event.created_at)}">${date(event.created_at)}</time></li>`).join("")}</ol>` : "<p>Событий пока нет.</p>"}
    <div class="error" role="alert" hidden></div>
    <div class="dialog-actions">${requestAction(info, profile)}</div>`;
}

export function adminForm(type) {
  const room = type === "room";
  return `<form class="form" data-form="${type}">
    ${room ? `<label class="field"><span>Номер комнаты</span><input name="room_number" placeholder="Например, 305" maxlength="10" required></label>` : `
      <label class="field"><span>ФИО мастера</span><input name="full_name" maxlength="150" autocomplete="name" required></label>
      <label class="field"><span>Телефон</span><input name="phone" type="tel" inputmode="tel" placeholder="+7 900 000-00-00" maxlength="40" autocomplete="tel" required></label>
      <label class="field"><span>Специализация</span><select name="specialization" required>${options({ "": "Выберите специализацию", ...categories })}</select></label>
      <div class="field"><label for="worker-password">Пароль для входа</label><span class="password-field"><input id="worker-password" name="password" type="password" minlength="8" maxlength="128" autocomplete="new-password" required>
        <button type="button" class="icon-btn" data-action="password" aria-pressed="false" aria-label="Показать пароль">${icon("eye")}</button></span><small class="field-hint">От 8 до 128 символов</small></div>
    `}
    <div class="error" role="alert" hidden></div>
    <div class="dialog-actions"><button type="submit" class="btn primary">${room ? "Добавить комнату" : "Добавить мастера"}</button></div>
  </form>`;
}
