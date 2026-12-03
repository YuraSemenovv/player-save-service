"""Local JSON API for reading and updating player saves."""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3

from .repository import SaveError, SaveRepository

MAX_BODY = 4096
ERROR_STATUS = {
    "invalid_handle": HTTPStatus.BAD_REQUEST,
    "invalid_action": HTTPStatus.BAD_REQUEST,
    "invalid_revision": HTTPStatus.BAD_REQUEST,
    "unauthorized": HTTPStatus.UNAUTHORIZED,
    "handle_taken": HTTPStatus.CONFLICT,
    "version_conflict": HTTPStatus.CONFLICT,
}


class RequestError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


class SaveRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def dispatch(self, method):
        try:
            status, data = self.route(method)
        except SaveError as error:
            status = ERROR_STATUS[error.code]
            data = {"code": error.code, "message": str(error)}
        except RequestError as error:
            status = error.status
            data = {"code": error.code, "message": str(error)}
        except sqlite3.Error:
            status = HTTPStatus.SERVICE_UNAVAILABLE
            data = {"code": "storage_unavailable", "message": "Хранилище недоступно."}
        self.respond(status, data)

    def route(self, method):
        repository = self.server.repository
        if self.path == "/health" and method == "GET":
            return HTTPStatus.OK, {"status": "ok"}
        if self.path == "/v1/players" and method == "POST":
            body = self.read_object({"handle"})
            return HTTPStatus.CREATED, repository.create(body["handle"])
        if self.path == "/v1/player" and method == "GET":
            return HTTPStatus.OK, repository.load(self.bearer_token())
        if self.path == "/v1/player/quests" and method == "POST":
            token = self.bearer_token()
            body = self.read_object({"action", "revision"})
            return HTTPStatus.OK, repository.apply_quest(token, body["action"], body["revision"])
        raise RequestError(HTTPStatus.NOT_FOUND, "not_found", "Маршрут не найден.")

    def bearer_token(self):
        scheme, _, value = self.headers.get("Authorization", "").partition(" ")
        return value.strip() if scheme.lower() == "bearer" else ""

    def read_object(self, expected):
        if self.headers.get_content_type() != "application/json":
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "content_type", "Ожидается application/json.")
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = 0
        if size > MAX_BODY:
            raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body_too_large", "Тело запроса слишком большое.")
        if size <= 0:
            raise RequestError(HTTPStatus.BAD_REQUEST, "invalid_body", "Пустое тело запроса.")
        try:
            body = json.loads(self.rfile.read(size).decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError, TimeoutError) as error:
            raise RequestError(HTTPStatus.BAD_REQUEST, "invalid_body", "Некорректный JSON.") from error
        if not isinstance(body, dict) or body.keys() != expected:
            raise RequestError(HTTPStatus.BAD_REQUEST, "invalid_fields", "Некорректный состав полей.")
        return body

    def respond(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if status == HTTPStatus.UNAUTHORIZED:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        self.wfile.write(data)


class SaveServer(ThreadingHTTPServer):
    def __init__(self, database, port=8000):
        self.repository = SaveRepository(database)
        super().__init__(("127.0.0.1", port), SaveRequestHandler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address


def main():
    parser = argparse.ArgumentParser(description="Сервер игровых сохранений")
    parser.add_argument("--db", type=Path, default=Path("players.sqlite"))
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with SaveServer(args.db, args.port) as server:
        print(f"Player Save Service: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
