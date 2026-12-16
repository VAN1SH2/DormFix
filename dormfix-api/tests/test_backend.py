import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import psycopg
import uvicorn
from cryptography.fernet import Fernet

from app.database import connect_database
from app.setup import InitialCommandant, create_commandant, migrate_database


def postgres_bin(name: str) -> str:
    executable = name + (".exe" if os.name == "nt" else "")
    configured = os.getenv("POSTGRES_BIN")
    installed = Path("C:/Program Files/PostgreSQL/18/bin") / executable
    path = Path(configured) / executable if configured else installed
    if path.is_file():
        return str(path)
    found = shutil.which(executable)
    if found is None:
        raise RuntimeError("Set POSTGRES_BIN to the directory containing initdb, postgres and pg_ctl")
    return found


@contextmanager
def temporary_postgres():
    with tempfile.TemporaryDirectory(prefix="dorm-backend-tests-") as temp:
        root = Path(temp)
        data = root / "data"
        password = secrets.token_urlsafe(32)
        pw_file = root / "password"
        pw_file.write_text(password, encoding="ascii")
        subprocess.run(
            [
                postgres_bin("initdb"), "-D", str(data), "-U", "backend_test",
                "--pwfile", str(pw_file), "--auth=scram-sha-256", "--encoding=UTF8", "--locale=C",
            ],
            check=True, stdout=subprocess.DEVNULL,
        )
        pw_file.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        test_url = f"postgresql://backend_test:{password}@127.0.0.1:{port}/postgres"
        with (root / "postgres.log").open("w+b") as log:
            process = subprocess.Popen(
                [postgres_bin("postgres"), "-D", str(data), "-h", "127.0.0.1", "-p", str(port)],
                stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    try:
                        with psycopg.connect(test_url, connect_timeout=1):
                            break
                    except psycopg.OperationalError:
                        if process.poll() is not None:
                            break
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Temporary PostgreSQL did not start")
                if process.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(log.read().decode(errors="replace"))
                yield test_url
            finally:
                if process.poll() is None:
                    subprocess.run(
                        [postgres_bin("pg_ctl"), "stop", "-D", str(data), "-m", "fast"],
                        check=True, stdout=subprocess.DEVNULL,
                    )
                    process.wait(timeout=15)


@contextmanager
def running_api():
    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 8
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("Test API did not start")
        yield "http://127.0.0.1:" + str(server.servers[0].sockets[0].getsockname()[1])
    finally:
        server.should_exit = True
        thread.join(5)


class BackendIntegrationTest(unittest.TestCase):
    def test_dormitory_workflow(self):
        service_key = secrets.token_urlsafe(32)
        password = secrets.token_urlsafe(16)
        with temporary_postgres() as url, patch.dict(os.environ, {
            "DATABASE_URL": url,
            "AUTH_TOKEN_SECRET": secrets.token_urlsafe(32),
            "PHONE_LOOKUP_SECRET": secrets.token_urlsafe(32),
            "PHONE_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "TELEGRAM_SERVICE_SECRET": service_key,
        }):
            self.assertEqual(len(migrate_database()), 6)
            self.assertEqual(len(migrate_database()), 5)
            with connect_database() as db:
                for dormitory, phone in [("51", "+79000000001"), ("52", "+79000000002")]:
                    create_commandant(db, InitialCommandant(
                        dormitory_number=dormitory, full_name="Test Commandant",
                        phone=phone, password=password,
                    ))
            with running_api() as base:
                self.verify_api(base, service_key, password)

    def verify_api(self, base, service_key, password):
        def call(path, payload=None, *, method=None, token=None, bot=False, expect=200):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            if bot:
                headers["X-Telegram-Service-Key"] = service_key
            body = json.dumps(payload).encode() if payload is not None else None
            req = Request(base + path, body, headers, method=method)
            try:
                response = urlopen(req, timeout=10)
            except HTTPError as error:
                response = error
            with response:
                data = response.read()
                result = json.loads(data) if data else None
                if expect is None:
                    return response.code, result
                self.assertEqual(response.code, expect, (path, result))
                return result

        def login(phone):
            return call("/auth/login", {"login": phone, "password": password})["access_token"]

        call("/health")
        call("/requests", expect=401)
        commandant = login("+79000000001")
        other_commandant = login("+79000000002")
        room = call("/rooms", {"room_number": "201"}, token=commandant, expect=201)
        self.assertEqual(call("/rooms", token=commandant), [room])
        self.assertEqual(call("/rooms", token=other_commandant), [])
        for number in ("2-02", "2-10", "10-01", "16-03"):
            call("/rooms", {"room_number": number}, token=commandant, expect=201)
        first_page = call("/rooms?sort=number_asc&limit=2", token=commandant)
        next_page = call("/rooms?sort=number_asc&limit=2&offset=2", token=commandant)
        self.assertEqual([row["room_number"] for row in first_page + next_page], ["2-02", "2-10", "10-01", "16-03"])
        matching = call("/rooms?search=2-&sort=number_desc", token=commandant)
        self.assertEqual([row["room_number"] for row in matching], ["2-10", "2-02"])
        self.assertEqual(call("/rooms?search=2-&sort=number_desc", token=other_commandant), [])
        self.assertEqual(call("/rooms/floors", token=commandant), [2, 10, 16])
        self.assertEqual(call("/rooms/floors", token=other_commandant), [])
        floor_rooms = call("/rooms?floor=2&search=10&sort=floor_desc", token=commandant)
        self.assertEqual([row["room_number"] for row in floor_rooms], ["2-10"])
        all_floors = call("/rooms?sort=floor_desc", token=commandant)
        self.assertEqual([row["room_number"] for row in all_floors], ["16-03", "10-01", "2-10", "2-02", "201"])
        call("/auth/registration-codes", {"room_id": room["id"]}, token=other_commandant, expect=404)

        def invite():
            return call(
                "/auth/registration-codes", {"room_id": room["id"]}, token=commandant, expect=201,
            )["code"]

        web_registration = {
            "full_name": "Test Resident", "phone": "+7 900 000 00 03",
            "password": password, "invite_code": invite(),
        }
        call("/auth/register", web_registration, expect=201)
        call("/auth/register", web_registration, expect=400)
        resident = login("89000000003")
        profile = call("/auth/me", token=resident)
        self.assertEqual((profile["role"], profile["room_number"]), ("resident", "201"))
        call("/users", token=resident, expect=403)

        def staff(phone, specialty):
            user = call("/users/workers", {
                "full_name": "Test Worker", "phone": phone,
                "password": password, "specialization": specialty,
            }, token=commandant, expect=201)
            return user["id"], login(phone)

        first_worker = staff("+79000000004", "plumber")
        second_worker = staff("+79000000005", "plumber")
        _, electrician = staff("+79000000006", "electrician")
        self.assertEqual(len(call("/users?role=worker", token=commandant)), 3)
        self.assertEqual(len(call("/users", token=other_commandant)), 1)
        call(f"/users/{first_worker[0]}/active", {"is_active": False},
             method="PATCH", token=other_commandant, expect=404)

        link = call("/telegram/link-code", {}, token=resident, expect=201)["code"]
        call("/telegram/link", {"chat_id": 111, "code": link}, expect=403)
        call("/telegram/link", {"chat_id": 111, "code": link}, bot=True, expect=204)
        call("/telegram/link", {"chat_id": 112, "code": link}, bot=True, expect=400)

        website_password_code = call("/telegram/password-code", {"chat_id": 111}, bot=True, expect=201)["code"]
        call("/auth/set-password", {"code": website_password_code, "password": password}, expect=204)
        call("/auth/set-password", {"code": website_password_code, "password": password}, expect=400)
        call("/auth/me", token=resident, expect=401)
        resident = login("89000000003")

        other = {"chat_id": 222, "contact_user_id": 333, "phone": "+79000000007"}
        call("/telegram/check-phone", other, bot=True, expect=400)
        other["contact_user_id"] = 222
        self.assertFalse(call("/telegram/check-phone", other, bot=True)["registered"])
        call("/telegram/register", {**other, "full_name": "Test Bot Resident", "invite_code": invite()},
             bot=True, expect=201)
        code = call("/telegram/password-code", {"chat_id": 222}, bot=True, expect=201)["code"]
        call("/auth/set-password", {"code": code, "password": password}, expect=204)
        bot_resident = login(other["phone"])
        self.assertEqual(call("/auth/me", token=bot_resident)["room_id"], room["id"])
        call("/telegram/check-phone", other, expect=403)

        repair = call("/requests", {"category": "plumber", "description": "Tap"},
                      token=resident, expect=201)
        path = f"/requests/{repair['id']}"
        self.assertEqual(call("/telegram" + path + "?chat_id=111", bot=True)["status"], "created")
        call("/telegram" + path + "?chat_id=222", bot=True, expect=404)
        call(path, token=other_commandant, expect=404)
        call(path + "/cancel", token=other_commandant, method="POST", expect=404)
        call(path + "/claim", token=electrician, method="POST", expect=409)
        self.assertEqual(call("/requests?status=created", token=electrician), [])
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(
                lambda staff_user: call(path + "/claim", method="POST", token=staff_user[1], expect=None),
                [first_worker, second_worker],
            ))
        self.assertEqual(sorted(status for status, _ in outcomes), [200, 409])
        winner, loser = (first_worker, second_worker) if outcomes[0][0] == 200 else (second_worker, first_worker)
        active_path = f"/users/{winner[0]}/active"
        call(active_path, {"is_active": False}, method="PATCH", token=commandant, expect=409)
        call(path + "/complete", token=loser[1], method="POST", expect=409)
        completed = call(path + "/complete", token=winner[1], method="POST")
        self.assertEqual(completed["status"], "completed")
        self.assertIsNotNone(completed["closed_at"])
        self.assertEqual([event["event_type"] for event in completed["history"]],
                         ["created", "worker_changed", "status_changed", "status_changed"])

        notification_path = "/telegram/notifications"
        call(notification_path + "/claim", {}, expect=403)
        with ThreadPoolExecutor(2) as pool:
            batches = list(pool.map(lambda _: call(notification_path + "/claim", {}, bot=True), range(2)))
        leased = [notification for batch in batches for notification in batch]
        self.assertEqual(len(leased), 1)
        first_notice = leased[0]
        self.assertEqual((first_notice["chat_id"], first_notice["status"]), (111, "in_progress"))
        with connect_database() as db:
            db.execute("UPDATE public.telegram_notifications SET available_at = now() WHERE id = %s",
                       (first_notice["id"],))
        retry = call(notification_path + "/claim", {}, bot=True)[0]
        self.assertEqual(retry["id"], first_notice["id"])
        self.assertNotEqual(retry["lease_id"], first_notice["lease_id"])
        ack = notification_path + f"/{retry['id']}/ack"
        call(ack, {"lease_id": first_notice["lease_id"]}, bot=True, expect=409)
        call(ack, {"lease_id": retry["lease_id"]}, bot=True, expect=204)
        call(ack, {"lease_id": retry["lease_id"]}, bot=True, expect=204)
        second_notice = call(notification_path + "/claim", {}, bot=True)[0]
        self.assertEqual(second_notice["status"], "completed")

        created_in_bot = call("/telegram/requests", {"chat_id": 222, "request": {
            "category": "electrician", "description": "Light",
        }}, bot=True, expect=201)
        self.assertEqual(call("/requests", token=bot_resident)[0]["id"], created_in_bot["id"])
        cancelled = call(f"/requests/{created_in_bot['id']}/cancel", token=commandant, method="POST")
        self.assertEqual(cancelled["status"], "cancelled")
        call(active_path, {"is_active": False}, method="PATCH", token=commandant)
        call("/auth/me", token=winner[1], expect=401)
        call(active_path, {"is_active": True}, method="PATCH", token=commandant)
        call("/auth/me", token=winner[1], expect=401)

        assignment = f"/users/{profile['id']}/room"
        move = {"expected_room_id": room["id"], "room_number": "2-02"}
        call("/rooms", {"room_number": "31-01"}, token=other_commandant, expect=201)
        call(assignment, move, method="PATCH", token=other_commandant, expect=404)
        call(assignment, move, method="PATCH", token=resident, expect=403)
        call(assignment, move, method="PATCH", token=winner[1], expect=401)
        call(assignment, {**move, "room_number": "31-01"}, method="PATCH", token=commandant, expect=404)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(
                lambda _: call(assignment, move, method="PATCH", token=commandant, expect=None), range(2),
            ))
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        moved = call("/auth/me", token=resident)
        self.assertEqual(moved["room_number"], "2-02")
        for number, contains in [("201", False), ("2-02", True)]:
            entry, = call(f"/rooms?include_residents=true&search={number}", token=commandant)
            self.assertEqual(any(row["id"] == profile["id"] for row in entry["residents"]), contains)
        new_request = {"category": "plumber", "description": "Leak after move"}
        self.assertEqual(call("/requests", new_request, token=resident, expect=201)["room_id"], moved["room_id"])

        call(assignment, {"expected_room_id": moved["room_id"], "room_number": None}, method="PATCH", token=commandant)
        self.assertIsNone(call("/auth/me", token=login("89000000003"))["room_id"])
        self.assertEqual(call("/users?unassigned=true", token=commandant)[0]["id"], profile["id"])
        self.assertEqual(call("/users?unassigned=true", token=other_commandant), [])
        self.assertEqual(call(path, token=resident)["room_id"], room["id"])
        self.assertEqual(call("/telegram" + path + "?chat_id=111", bot=True)["room_id"], room["id"])
        call("/requests", new_request, token=resident, expect=409)
        bot_request = {"chat_id": 111, "request": new_request}
        call("/telegram/requests", bot_request, bot=True, expect=409)

        call(assignment, {"expected_room_id": None, "room_number": "2-10"}, method="PATCH", token=commandant)
        self.assertEqual(call("/users?unassigned=true", token=commandant), [])
        self.assertEqual(call("/telegram/requests", bot_request, bot=True, expect=201)["room_number"], "2-10")

