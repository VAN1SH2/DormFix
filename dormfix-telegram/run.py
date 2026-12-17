import logging
import os
import re
import signal
from collections import OrderedDict
from dataclasses import dataclass, field
from secrets import token_hex
from threading import Event, Thread
from time import monotonic

from clients import MAX_PHOTO_BYTES, Dormfix, ServiceError, Telegram


LOG = logging.getLogger("dormfix-telegram")
CATEGORIES = {
    "plumber": "Сантехника",
    "electrician": "Электрика",
    "carpenter": "Столярные работы",
}
STATUS = {
    "created": "Новая",
    "in_progress": "В работе",
    "completed": "Выполнена",
    "cancelled": "Отменена",
}
CODE = re.compile(r"[A-Za-z0-9_-]{43}")
PAGE_SIZE = 6
MAX_PHOTOS = 3
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_TRACKED_CHATS = 4096


def inline(*rows):
    return {"inline_keyboard": rows}


def button(label, data):
    return {"text": label, "callback_data": data}


def menu():
    return {
        "keyboard": [
            [{"text": "Новая заявка"}, {"text": "Мои заявки"}],
            [{"text": "Пароль для сайта"}],
        ],
        "resize_keyboard": True,
    }


CONTACT = {
    "keyboard": [[{"text": "Отправить мой номер", "request_contact": True}]],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}
REMOVE_KEYBOARD = {"remove_keyboard": True}


@dataclass
class Pending:
    step: str
    values: dict = field(default_factory=dict)
    expires_at: float = field(default_factory=lambda: monotonic() + 900)


@dataclass
class ChatMessages:
    screen: list[int] = field(default_factory=list)
    hint: int | None = None


class Bot:
    def __init__(self, telegram, api, website):
        self.telegram = telegram
        self.api = api
        self.website = website.rstrip("/") + "/"
        self.pending = {}
        self.already_sent = OrderedDict()
        self.temporary = OrderedDict()

    def send(self, chat_id, text, markup=None):
        return self.telegram.send(chat_id, text, markup)["message_id"]

    def delete_temporary(self, chat_id, *message_ids):
        ids = [message_id for message_id in message_ids if message_id]
        if not ids:
            return
        try:
            self.telegram.call("deleteMessages", {"chat_id": chat_id, "message_ids": ids}, timeout=4)
        except ServiceError as error:
            LOG.debug("Не удалось удалить временные сообщения (%s)", error.status)

    def chat_messages(self, chat_id):
        messages = self.temporary.setdefault(chat_id, ChatMessages())
        self.temporary.move_to_end(chat_id)
        if len(self.temporary) > MAX_TRACKED_CHATS:
            self.temporary.popitem(last=False)
        return messages

    def show(self, chat_id, text, markup=None):
        chunks = [text[start:start + 1800] for start in range(0, len(text), 1800)]
        sent = []
        try:
            for chunk in chunks[:-1]:
                sent.append(self.send(chat_id, chunk))
            sent.append(self.send(chat_id, chunks[-1], markup))
        except ServiceError:
            self.delete_temporary(chat_id, *sent)
            raise
        messages = self.chat_messages(chat_id)
        self.delete_temporary(chat_id, *messages.screen, messages.hint)
        messages.screen = sent
        messages.hint = None

    def hint(self, chat_id, text, markup=None):
        sent = self.send(chat_id, text, markup)
        messages = self.chat_messages(chat_id)
        self.delete_temporary(chat_id, messages.hint)
        messages.hint = sent

    def finish_screen(self, chat_id, text):
        self.send(chat_id, text, menu())
        messages = self.temporary.pop(chat_id, None)
        if messages:
            self.delete_temporary(chat_id, *messages.screen, messages.hint)

    def set_pending(self, conversation_id, step, **values):
        self.pending[conversation_id] = Pending(step, values)

    def start(self, chat_id, invitation=None):
        self.pending.pop(chat_id, None)
        try:
            self.api.call("/requests", query={"chat_id": chat_id, "limit": 1})
        except ServiceError as error:
            if error.status != 404:
                raise
            if invitation:
                self.set_pending(chat_id, "invite_contact", invite_code=invitation)
                self.show(chat_id, "Приглашение получено. Поделитесь своим номером, чтобы зарегистрироваться.", CONTACT)
            else:
                self.show(chat_id, "Поделитесь своим номером, чтобы зарегистрироваться или привязать аккаунт жильца.", CONTACT)
            return
        if invitation:
            self.show(chat_id, "У вас уже есть аккаунт жильца. Если вы переехали, обратитесь к коменданту.", menu())
            return
        self.show(chat_id, "Здесь можно подать заявку, проверить её статус и получить уведомление о ходе ремонта.", menu())

    def request_link_code(self, chat_id):
        self.set_pending(chat_id, "link")
        self.show(
            chat_id,
            f"Войдите на сайт жильца и выберите «Привязать Telegram» в профиле. Пришлите код из кабинета.\n{self.website}",
            REMOVE_KEYBOARD,
        )

    def contact(self, chat_id, sender, contact, forwarded):
        if forwarded or contact.get("user_id") != sender:
            self.hint(chat_id, "Отправьте свой контакт через кнопку.", CONTACT)
            return
        data = {"chat_id": chat_id, "contact_user_id": sender, "phone": contact["phone_number"]}
        if self.api.call("/check-phone", body=data)["registered"]:
            self.request_link_code(chat_id)
            return
        pending = self.pending.get(chat_id)
        if pending and pending.step == "invite_contact" and pending.expires_at > monotonic():
            data.update(pending.values)
        self.set_pending(chat_id, "name", **data)
        self.show(chat_id, "Напишите ваши фамилию и имя.", REMOVE_KEYBOARD)

    def register(self, chat_id, data):
        self.api.call("/register", body=data)
        self.pending.pop(chat_id, None)
        self.finish_screen(chat_id, "Вы зарегистрированы. Теперь можно подать заявку.")

    def new_request(self, chat_id):
        self.api.call("/requests", query={"chat_id": chat_id, "limit": 1})
        draft = token_hex(6)
        self.set_pending(chat_id, "category", draft=draft)
        self.show(
            chat_id, "Выберите категорию заявки.",
            inline(*([button(label, f"category:{draft}:{key}")] for key, label in CATEGORIES.items())),
        )

    def request_list(self, chat_id, status="", offset=0):
        query = {"chat_id": chat_id, "limit": PAGE_SIZE + 1, "offset": offset}
        if status:
            query["status"] = status
        requests = self.api.call("/requests", query=query)
        entries = requests[:PAGE_SIZE]
        rows = [[button("Все", "list:all:0"), button("Новые", "list:created:0")],
                [button("В работе", "list:in_progress:0"), button("Выполненные", "list:completed:0"),
                 button("Отменённые", "list:cancelled:0")]]
        for item in entries:
            rows.append([button(
                f"№{item['id']} · {CATEGORIES[item['category']]} · {STATUS[item['status']]}",
                f"item:{item['id']}",
            )])
        page = []
        if offset:
            page.append(button("Назад", f"list:{status or 'all'}:{max(0, offset - PAGE_SIZE)}"))
        if len(requests) > PAGE_SIZE:
            page.append(button("Далее", f"list:{status or 'all'}:{offset + PAGE_SIZE}"))
        if page:
            rows.append(page)
        self.show(chat_id, "Мои заявки" if entries else "В этом списке пока нет заявок.", inline(*rows))

    def request_detail(self, chat_id, request_id):
        result = self.api.call(f"/requests/{request_id}", query={"chat_id": chat_id})
        category = CATEGORIES[result["category"]]
        status = STATUS[result["status"]]
        description = result["description"]
        heading = (
            f"Заявка №{request_id}\n"
            f"{category} · {status}\n"
            f"Общежитие №{result['dormitory_number']}, комната {result['room_number']}\n\n"
        )
        events = []
        for event in result["history"]:
            if event["event_type"] == "worker_changed":
                events.append("Назначен мастер")
            elif event["new_status"] in STATUS:
                events.append(STATUS[event["new_status"]])
        message = heading + description
        if result.get("photos"):
            message += f"\n\nФотографий в заявке: {len(result['photos'])}"
        if events:
            message += "\n\nИстория\n" + "\n".join("• " + event for event in events)
        self.show(chat_id, message, inline([button("К списку заявок", "list:all:0")]))

    def password_code(self, chat_id):
        result = self.api.call("/password-code", body={"chat_id": chat_id})
        self.finish_screen(
            chat_id,
            f"Код для установки пароля на сайте\n{result['code']}\n\n"
            "Код действует 10 минут. Введите его на сайте и придумайте пароль.\n"
            f"{self.website}#set-password",
        )

    def request_confirmation(self, chat_id, pending, message):
        draft = pending.values["draft"]
        rows = [[button("Отправить заявку", f"submit:{draft}")]]
        if pending.values["files"]:
            rows.append([button("Убрать все фото", f"clearphotos:{draft}")])
        self.show(chat_id, message, inline(*rows))

    def prepare_request(self, chat_id, category, description):
        if not 1 <= len(description) <= 5000:
            self.hint(chat_id, "Напишите описание длиной до 5000 символов.")
            return None
        self.set_pending(
            chat_id, "photos", category=category, description=description, files=[], draft=token_hex(6),
        )
        return self.pending[chat_id]

    def attach_photo(self, chat_id, sizes, caption):
        pending = self.pending.get(chat_id)
        if not pending or pending.expires_at <= monotonic():
            return self.hint(chat_id, "Чтобы прикрепить фото, начните заявку через /new.")
        if pending.step == "description" and caption:
            pending = self.prepare_request(chat_id, pending.values["category"], caption)
            if pending is None:
                return
        if pending.step != "photos":
            return self.hint(chat_id, "Сначала укажите категорию и опишите поломку.")
        files = pending.values["files"]
        if len(files) >= MAX_PHOTOS:
            return self.request_confirmation(chat_id, pending, "Уже добавлено 3 фото.")
        candidates = [size for size in sizes if (size.get("file_size") or 0) <= MAX_PHOTO_BYTES]
        if not candidates:
            return self.request_confirmation(chat_id, pending, "Выберите фото размером до 8 МБ.")
        chosen = max(candidates, key=lambda item: item.get("width", 0) * item.get("height", 0))
        if chosen["file_id"] not in files:
            files.append(chosen["file_id"])
        self.request_confirmation(chat_id, pending, f"Прикреплено фото: {len(files)} из {MAX_PHOTOS}.")

    def submit_request(self, chat_id, pending):
        category = pending.values["category"]
        description = pending.values["description"]
        files = pending.values["files"]
        if files:
            try:
                photos = [self.telegram.download_photo(file_id) for file_id in files]
            except ServiceError as error:
                message = "Одно из фото больше 8 МБ. Уберите фото и добавьте другие." if error.status == 413 else "Фото пока не загрузились. Попробуйте отправить заявку ещё раз."
                return self.request_confirmation(chat_id, pending, message)
            try:
                result = self.api.create_with_photos(chat_id, category, description, photos)
            except ServiceError as error:
                if error.status in {413, 415}:
                    return self.request_confirmation(chat_id, pending, str(error))
                raise
        else:
            result = self.api.call("/requests", body={
                "chat_id": chat_id, "request": {"category": category, "description": description},
            })
        self.pending.pop(chat_id, None)
        self.finish_screen(chat_id, f"Заявка №{result['id']} принята. Статус «Новая».")

    def continue_form(self, chat_id, text):
        pending = self.pending.get(chat_id)
        if not pending or pending.expires_at <= monotonic():
            return self.start(chat_id)
        if pending.step == "name":
            if not 1 <= len(text) <= 150:
                return self.hint(chat_id, "Фамилия и имя должны занимать до 150 символов.")
            if "invite_code" in pending.values:
                return self.register(chat_id, {**pending.values, "full_name": text})
            self.set_pending(chat_id, "register", **pending.values, full_name=text)
            return self.show(chat_id, "Пришлите код комнаты, который выдал комендант.")
        if pending.step in {"register", "link"} and not CODE.fullmatch(text):
            return self.hint(chat_id, "Проверьте код. Скопируйте его целиком и отправьте ещё раз.")
        if pending.step == "register":
            return self.register(chat_id, {**pending.values, "invite_code": text})
        if pending.step == "invite_contact":
            return self.hint(chat_id, "Нажмите кнопку «Отправить мой номер».", CONTACT)
        if pending.step == "link":
            self.api.call("/link", body={"chat_id": chat_id, "code": text})
            self.pending.pop(chat_id, None)
            return self.finish_screen(chat_id, "Аккаунт привязан. Ваши заявки доступны здесь и на сайте.")
        if pending.step == "description":
            draft = self.prepare_request(chat_id, pending.values["category"], text)
            if draft:
                self.request_confirmation(chat_id, draft, "Пришлите до 3 фото поломки или отправьте заявку без фото.")
            return
        if pending.step == "photos":
            return self.request_confirmation(chat_id, pending, "Пришлите фото или нажмите «Отправить заявку».")
        self.hint(chat_id, "Выберите категорию кнопкой или начните заново через /new.")

    def handle_text(self, chat_id, text):
        command = text.split(maxsplit=1)[0].split("@", 1)[0] if text.startswith("/") else text
        if command == "/start":
            argument = text.partition(" ")[2].strip()
            invitation = argument[2:] if argument.startswith("r_") and CODE.fullmatch(argument[2:]) else None
            self.start(chat_id, invitation)
        elif command == "/cancel":
            self.start(chat_id)
        elif command in {"/new", "Новая заявка"}:
            self.new_request(chat_id)
        elif command in {"/requests", "Мои заявки"}:
            self.pending.pop(chat_id, None)
            self.request_list(chat_id)
        elif command in {"/password", "Пароль для сайта"}:
            self.pending.pop(chat_id, None)
            self.password_code(chat_id)
        elif command == "/link":
            self.request_link_code(chat_id)
        elif command.startswith("/"):
            self.hint(chat_id, "Доступно /start, /new, /requests, /password и /link.")
        else:
            self.continue_form(chat_id, text)

    def callback(self, chat_id, callback):
        self.telegram.call("answerCallbackQuery", {"callback_query_id": callback["id"]})
        data = callback.get("data", "").split(":")
        if data[0] == "category" and len(data) == 3 and data[2] in CATEGORIES:
            pending = self.pending.get(chat_id)
            if (
                pending and pending.step == "category"
                and pending.expires_at > monotonic() and pending.values["draft"] == data[1]
            ):
                self.set_pending(chat_id, "description", category=data[2])
                self.show(chat_id, "Опишите, что нужно починить. Чтобы выйти из формы, отправьте /cancel.")
        elif data[0] == "item" and len(data) == 2 and data[1].isascii() and data[1].isdigit():
            self.request_detail(chat_id, int(data[1]))
        elif data[0] == "list" and len(data) == 3 and data[1] in {*STATUS, "all"} and data[2].isascii() and data[2].isdigit():
            self.request_list(chat_id, "" if data[1] == "all" else data[1], int(data[2]))
        elif data[0] in {"submit", "clearphotos"} and len(data) == 2:
            pending = self.pending.get(chat_id)
            if pending and pending.step == "photos" and pending.expires_at > monotonic() and pending.values["draft"] == data[1]:
                if data[0] == "submit":
                    self.submit_request(chat_id, pending)
                else:
                    pending.values["files"].clear()
                    self.request_confirmation(chat_id, pending, "Фото убраны. Можно прикрепить другие или отправить заявку.")

    def handle_update(self, update):
        callback = update.get("callback_query")
        message = callback.get("message", {}) if callback else update.get("message", {})
        chat = message.get("chat", {})
        sender = (callback or message).get("from", {}).get("id")
        if chat.get("type") != "private" or chat.get("id") != sender:
            return

        chat_id = sender
        try:
            if callback:
                self.callback(chat_id, callback)
            elif "contact" in message:
                self.contact(chat_id, sender, message["contact"], bool(message.get("forward_origin")))
            elif "photo" in message:
                self.attach_photo(chat_id, message["photo"], message.get("caption", "").strip())
            elif message.get("document", {}).get("mime_type") in PHOTO_TYPES:
                self.attach_photo(chat_id, [message["document"]], message.get("caption", "").strip())
            elif text := message.get("text", "").strip():
                self.handle_text(chat_id, text)
            elif chat_id in self.pending:
                self.hint(chat_id, "В этом шаге отправьте текст или используйте кнопку.")
        except ServiceError as error:
            if error.service != "DormFix":
                raise
            self.report_api_error(chat_id, error)

    def report_api_error(self, chat_id, error):
        if error.status == 404:
            self.hint(chat_id, "Запись недоступна. Для регистрации или привязки нажмите /start.")
        elif error.status == 401:
            self.hint(chat_id, "Аккаунт недоступен. Обратитесь к коменданту.")
        elif error.status in {400, 409}:
            self.hint(chat_id, f"{error}. Проверьте данные или нажмите /start.")
        elif error.status == 422:
            self.hint(chat_id, "Проверьте введённые данные.")
        else:
            self.hint(chat_id, "Сервис сейчас недоступен. Попробуйте чуть позже.")

    def notifications(self, stop):
        while not stop.is_set():
            try:
                notices = self.api.call("/notifications/claim", body={"limit": 10})
            except ServiceError as error:
                LOG.warning("Очередь уведомлений недоступна (%s)", error.status)
                stop.wait(10)
                continue
            for notice in notices:
                if stop.is_set():
                    break
                notification_id = notice["id"]
                try:
                    if notification_id not in self.already_sent:
                        self.send(
                            notice["chat_id"],
                            f"Статус заявки №{notice['request_id']} изменился. "
                            f"Теперь «{STATUS[notice['status']]}».",
                        )
                        self.already_sent[notification_id] = None
                        if len(self.already_sent) > 512:
                            self.already_sent.popitem(last=False)
                    self.api.call(f"/notifications/{notification_id}/ack", body={"lease_id": notice["lease_id"]})
                except ServiceError as error:
                    LOG.warning("Повторная попытка доставки уведомления (%s)", error.status)
                    if error.retry_after:
                        stop.wait(min(error.retry_after, 60))
            stop.wait(4)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    token = os.environ.get("DORMFIX_TELEGRAM_TOKEN", "")
    service_key = os.environ.get("TELEGRAM_SERVICE_SECRET", "")
    api_base = os.environ.get("DORMFIX_API_BASE", "").strip().rstrip("/")
    if not token or len(service_key) < 32:
        raise SystemExit("Укажите токен Telegram и ключ TELEGRAM_SERVICE_SECRET в окружении.")
    if not api_base:
        raise SystemExit("Укажите адрес API в DORMFIX_API_BASE.")
    telegram = Telegram(token, os.environ.get("DORMFIX_TELEGRAM_PROXY"))
    api = Dormfix(
        api_base,
        service_key,
        os.environ.get("DORMFIX_API_BIND_ADDRESS"),
    )
    bot = Bot(telegram, api, os.environ.get("DORMFIX_STUDENT_URL") or f"{api_base}/student/")
    stop = Event()

    def shutdown(_signum, _frame):
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    info = telegram.call("getMe")
    if telegram.call("getWebhookInfo")["url"]:
        raise SystemExit("В Telegram настроен вебхук. Запуск опроса остановлен.")
    telegram.call("setMyCommands", {"commands": [
        {"command": "start", "description": "Открыть меню"},
        {"command": "new", "description": "Подать заявку"},
        {"command": "requests", "description": "Посмотреть мои заявки"},
        {"command": "password", "description": "Получить код для сайта"},
        {"command": "link", "description": "Привязать аккаунт с сайта"},
        {"command": "cancel", "description": "Выйти из текущего шага"},
    ]})
    LOG.info("Подключён @%s", info["username"])
    notifications = Thread(target=bot.notifications, args=(stop,), daemon=True)
    notifications.start()
    offset = 0
    while not stop.is_set():
        try:
            updates = telegram.call("getUpdates", {
                "offset": offset, "timeout": 25, "allowed_updates": ["message", "callback_query"],
            }, timeout=32)
        except ServiceError as error:
            LOG.warning("Не удалось получить обновления Telegram (%s)", error.status)
            stop.wait(min(error.retry_after or 5, 60))
            continue
        for update in updates:
            if stop.is_set():
                break
            try:
                bot.handle_update(update)
            except ServiceError as error:
                LOG.warning("Ошибка обработки обновления (%s: %s)", error.service, error.status)
            offset = update["update_id"] + 1


if __name__ == "__main__":
    try:
        main()
    except ServiceError as error:
        raise SystemExit(f"Сервис {error.service} недоступен (HTTP {error.status}).") from None
