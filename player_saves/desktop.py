"""Tkinter demonstration client for the loopback save service."""

import argparse
from http.client import HTTPException
import json
import tkinter as tk
from tkinter import ttk
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


class ClientError(Exception):
    def __init__(self, message, code="connection_error"):
        super().__init__(message)
        self.code = code


class SaveClient:
    def __init__(self, port=8000):
        self.address = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}))

    def request(self, route, payload=None, token=None):
        headers = {"Accept": "application/json"}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        try:
            request = Request(self.address + route, data=data, headers=headers)
            with self.opener.open(request, timeout=3) as response:
                return json.load(response)
        except HTTPError as error:
            with error:
                try:
                    details = json.load(error)
                except (ValueError, OSError, HTTPException):
                    raise ClientError(f"Ошибка HTTP {error.code}.") from error
                if isinstance(details, dict):
                    raise ClientError(
                        details.get("message", f"Ошибка HTTP {error.code}."),
                        details.get("code", "http_error"),
                    ) from error
                raise ClientError(f"Ошибка HTTP {error.code}.") from error
        except (ValueError, URLError, OSError, HTTPException) as error:
            raise ClientError("Нет ответа сервера. Проверьте запуск и порт.") from error

    def register(self, handle):
        return self.request("/v1/players", {"handle": handle})

    def load(self, token):
        return self.request("/v1/player", token=token)

    def quest(self, token, action, revision):
        return self.request("/v1/player/quests", {"action": action, "revision": revision}, token)


class SaveWindow:
    def __init__(self, root, client):
        self.root = root
        self.client = client
        self.handle = tk.StringVar(master=root)
        self.token = tk.StringVar(master=root)
        self.status = tk.StringVar(master=root, value="Создайте игрока или загрузите сохранение.")
        self.summary = tk.StringVar(master=root, value="Сохранение не загружено")
        self.profile = None
        self.loaded_token = None

        root.title("Player Save Service")
        root.minsize(630, 400)
        body = ttk.Frame(root, padding=18)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(5, weight=1)

        ttk.Label(body, text="Профиль игрока", font=("Segoe UI", 18, "bold")).grid(
            row=0, column=0, columnspan=4, sticky="w"
        )
        ttk.Label(body, text=client.address).grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 12))
        ttk.Label(body, text="Имя нового игрока").grid(row=2, column=0, sticky="w", padx=(0, 10))
        ttk.Entry(body, textvariable=self.handle).grid(row=2, column=1, sticky="ew")
        ttk.Button(body, text="Создать", command=self.register).grid(row=2, column=2, padx=6)
        ttk.Label(body, text="Ключ игрока").grid(row=3, column=0, sticky="w")
        ttk.Entry(body, textvariable=self.token, show="*").grid(row=3, column=1, sticky="ew", pady=6)
        ttk.Button(body, text="Загрузить", command=self.load).grid(row=3, column=2, padx=6)
        ttk.Button(body, text="Копировать", command=self.copy_token).grid(row=3, column=3)

        ttk.Label(body, textvariable=self.summary).grid(row=4, column=0, columnspan=4, sticky="w", pady=(12, 6))
        self.inventory = ttk.Treeview(body, columns=("item", "qty"), show="headings", height=5)
        self.inventory.heading("item", text="Предмет")
        self.inventory.heading("qty", text="Количество")
        self.inventory.column("qty", width=110, stretch=False, anchor="center")
        self.inventory.grid(row=5, column=0, columnspan=4, sticky="nsew")

        actions = ttk.Frame(body)
        actions.grid(row=6, column=0, columnspan=4, sticky="w", pady=(10, 4))
        self.quest_buttons = []
        for action, label in (("training", "Тренировка"), ("dungeon", "Подземелье")):
            button = ttk.Button(actions, text=label, command=lambda name=action: self.quest(name))
            button.pack(side="left", padx=(0, 6))
            self.quest_buttons.append(button)
        ttk.Label(body, textvariable=self.status, wraplength=560).grid(row=7, column=0, columnspan=4, sticky="w")
        self.token.trace_add("write", self.invalidate_profile)
        self.display(None)

    def invalidate_profile(self, *_):
        self.display(None)

    def display(self, profile):
        self.profile = profile
        self.loaded_token = self.token.get().strip() if profile is not None else None
        self.inventory.delete(*self.inventory.get_children())
        for button in self.quest_buttons:
            button.state(["!disabled"] if profile is not None else ["disabled"])
        if profile is None:
            self.summary.set("Сохранение не загружено")
            return
        self.summary.set(
            f"{profile['handle']}   Уровень {profile['level']}   Опыт {profile['xp']}   "
            f"Монеты {profile['coins']}   Версия {profile['revision']}"
        )
        for item, quantity in profile["inventory"].items():
            self.inventory.insert("", "end", values=(item, quantity))

    def register(self):
        try:
            registration = self.client.register(self.handle.get().strip())
        except ClientError as error:
            self.status.set(str(error))
            return
        self.token.set(registration["token"])
        self.display(registration["player"])
        self.status.set("Игрок создан. Скопируйте ключ для входа во втором окне.")

    def load(self):
        try:
            profile = self.client.load(self.token.get().strip())
        except ClientError as error:
            self.display(None)
            self.status.set(str(error))
            return
        self.display(profile)
        self.status.set("Сохранение загружено.")

    def quest(self, action):
        if self.profile is None:
            return
        try:
            profile = self.client.quest(self.loaded_token, action, self.profile["revision"])
        except ClientError as error:
            if error.code == "version_conflict":
                self.display(None)
                self.status.set("Сохранение уже обновлено в другом окне. Нажмите «Загрузить».")
            else:
                self.status.set(str(error))
            return
        self.display(profile)
        self.status.set("Награда сохранена.")

    def copy_token(self):
        token = self.token.get().strip()
        if token:
            self.root.clipboard_clear()
            self.root.clipboard_append(token)
            self.status.set("Ключ скопирован.")


def main():
    parser = argparse.ArgumentParser(description="Демонстрационный клиент игровых сохранений")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    root = tk.Tk()
    SaveWindow(root, SaveClient(args.port))
    root.mainloop()


if __name__ == "__main__":
    main()
