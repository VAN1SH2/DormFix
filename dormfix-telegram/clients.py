import json
from functools import partial
from http.client import HTTPSConnection
from secrets import token_hex
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener


MAX_PHOTO_BYTES = 8 * 1024 * 1024


class ServiceError(Exception):
    def __init__(self, service, status, detail=None, retry_after=0):
        super().__init__(detail if isinstance(detail, str) else f"{service}: HTTP {status}")
        self.service = service
        self.status = status
        self.retry_after = retry_after


class JsonClient:
    def __init__(self, base, service, headers=None, handlers=()):
        self.base = base.rstrip("/")
        self.service = service
        self.headers = {"Accept": "application/json", **(headers or {})}
        self.opener = build_opener(*handlers)

    def request(self, path, *, query=None, body=None, content_type="application/json", timeout=12):
        headers = self.headers.copy()
        data = body
        if body is not None:
            headers["Content-Type"] = content_type
            if not isinstance(body, bytes):
                data = json.dumps(body).encode()
        suffix = "?" + urlencode(query) if query else ""
        request = Request(
            self.base + path + suffix,
            data,
            headers,
        )
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return None if response.status == 204 else json.load(response)
        except HTTPError as error:
            with error:
                try:
                    payload = json.load(error)
                except (ValueError, OSError):
                    payload = {}
            retry_after = payload.get("parameters", {}).get("retry_after", 0)
            raise ServiceError(
                self.service, error.code, payload.get("detail"), retry_after
            ) from None
        except (URLError, TimeoutError, OSError, ValueError):
            raise ServiceError(self.service, 503) from None


class Telegram:
    def __init__(self, token, proxy=None):
        handlers = (ProxyHandler({"https": proxy}),) if proxy else ()
        self.client = JsonClient("https://api.telegram.org/bot" + token, "Telegram", handlers=handlers)
        self.file_base = "https://api.telegram.org/file/bot" + token

    def call(self, method, body=None, timeout=12):
        result = self.client.request("/" + method, body=body or {}, timeout=timeout)
        if not result.get("ok"):
            raise ServiceError(
                "Telegram", result.get("error_code", 500),
                retry_after=result.get("parameters", {}).get("retry_after", 0),
            )
        return result["result"]

    def send(self, chat_id, text, markup=None):
        body = {"chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True}}
        if markup:
            body["reply_markup"] = markup
        return self.call("sendMessage", body)

    def download_photo(self, file_id):
        file = self.call("getFile", {"file_id": file_id})
        path = file.get("file_path", "")
        if not path or any(part in {"", ".", ".."} for part in path.split("/")):
            raise ServiceError("Telegram", 502)
        if (file.get("file_size") or 0) > MAX_PHOTO_BYTES:
            raise ServiceError("Telegram", 413)
        try:
            with self.client.opener.open(self.file_base + "/" + quote(path), timeout=25) as response:
                data = response.read(MAX_PHOTO_BYTES + 1)
        except HTTPError as error:
            error.close()
            raise ServiceError("Telegram", error.code) from None
        except (URLError, OSError):
            raise ServiceError("Telegram", 503) from None
        if len(data) > MAX_PHOTO_BYTES:
            raise ServiceError("Telegram", 413)
        return data


class BoundHTTPSHandler(HTTPSHandler):
    def __init__(self, address):
        super().__init__()
        self.connection = partial(HTTPSConnection, source_address=(address, 0))

    def https_open(self, request):
        return self.do_open(self.connection, request, context=self._context)


class Dormfix(JsonClient):
    def __init__(self, base, service_key, bind_address=None):
        handlers = [ProxyHandler({})]
        if bind_address:
            handlers.append(BoundHTTPSHandler(bind_address))
        super().__init__(base, "DormFix", {"X-Telegram-Service-Key": service_key}, handlers)

    def call(self, path, **kwargs):
        return self.request("/telegram" + path, **kwargs)

    def create_with_photos(self, chat_id, category, description, photos):
        boundary = "dormfix-" + token_hex(16)
        chunks = []
        for field, value in {"chat_id": str(chat_id), "category": category, "description": description}.items():
            chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode())
        for number, content in enumerate(photos, start=1):
            headers = (
                f'--{boundary}\r\nContent-Disposition: form-data; name="photos"; filename="photo-{number}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode()
            chunks.extend([headers, content, b"\r\n"])
        chunks.append(f"--{boundary}--\r\n".encode())
        return self.call(
            "/requests/with-photos",
            body=b"".join(chunks),
            content_type=f"multipart/form-data; boundary={boundary}",
            timeout=60,
        )
