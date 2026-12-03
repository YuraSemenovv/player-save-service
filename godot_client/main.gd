extends Control

const BASE_URL := "http://127.0.0.1:8000"

var request := HTTPRequest.new()
var player_name := LineEdit.new()
var token := LineEdit.new()
var summary := Label.new()
var inventory := Label.new()
var status := Label.new()
var actions: Array[Button] = []
var revision := -1
var pending := ""


func _ready() -> void:
    request.timeout = 5.0
    add_child(request)
    request.request_completed.connect(_receive)
    var panel := VBoxContainer.new()
    add_child(panel)
    panel.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    panel.offset_left = 28
    panel.offset_top = 28
    panel.offset_right = -28
    panel.offset_bottom = -28
    panel.add_theme_constant_override("separation", 10)
    var title := Label.new()
    title.text = "Игровое сохранение"
    title.add_theme_font_size_override("font_size", 25)
    panel.add_child(title)
    player_name.placeholder_text = "Имя нового игрока"
    panel.add_child(player_name)
    _button(panel, "Создать игрока", _register)
    token.placeholder_text = "Ключ игрока"
    token.secret = true
    token.text_changed.connect(func(_value: String): _reset_profile())
    panel.add_child(token)
    _button(panel, "Загрузить сохранение", _load_player)
    _button(panel, "Копировать ключ", _copy_key)
    panel.add_child(summary)
    panel.add_child(inventory)
    _button(panel, "Тренировка", func(): _quest("training"))
    _button(panel, "Подземелье", func(): _quest("dungeon"))
    status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    panel.add_child(status)
    status.text = "Сервер: " + BASE_URL
    _reset_profile()


func _button(panel: VBoxContainer, title: String, action: Callable) -> void:
    var button := Button.new()
    button.text = title
    button.pressed.connect(action)
    panel.add_child(button)
    actions.append(button)


func _refresh_controls() -> void:
    var busy := not pending.is_empty()
    player_name.editable = not busy
    token.editable = not busy
    for button in actions:
        button.disabled = busy
    actions[3].disabled = busy or revision < 0
    actions[4].disabled = busy or revision < 0


func _reset_profile() -> void:
    revision = -1
    summary.text = "Сохранение не загружено"
    inventory.text = "Инвентарь: —"
    _refresh_controls()


func _register() -> void:
    _send("register", "/v1/players", HTTPClient.METHOD_POST,
        JSON.stringify({"handle": player_name.text.strip_edges()}))


func _load_player() -> void:
    _send("load", "/v1/player", HTTPClient.METHOD_GET)


func _copy_key() -> void:
    if not token.text.is_empty():
        DisplayServer.clipboard_set(token.text)
        status.text = "Ключ скопирован."


func _quest(action: String) -> void:
    if revision < 0:
        return
    var body := '{"action":%s,"revision":%d}' % [JSON.stringify(action), revision]
    _send("quest", "/v1/player/quests", HTTPClient.METHOD_POST, body)


func _send(kind: String, route: String, method: HTTPClient.Method, body: String = "") -> void:
    if not pending.is_empty():
        return
    var headers := PackedStringArray(["Accept: application/json"])
    if method == HTTPClient.METHOD_POST:
        headers.append("Content-Type: application/json")
    if kind != "register":
        headers.append("Authorization: Bearer " + token.text.strip_edges())
    var result := request.request(BASE_URL + route, headers, method, body)
    if result != OK:
        status.text = "Не удалось отправить запрос."
        return
    pending = kind
    status.text = "Ожидание ответа…"
    _refresh_controls()


func _receive(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
    var kind := pending
    pending = ""
    _refresh_controls()
    if result != HTTPRequest.RESULT_SUCCESS:
        status.text = "Проверьте, запущен ли сервер на порту 8000."
        return
    var response: Variant = JSON.parse_string(body.get_string_from_utf8())
    if not response is Dictionary:
        status.text = "Сервер вернул некорректный ответ."
        return
    if code != 200 and code != 201:
        status.text = str(response.get("message", "Ошибка HTTP %d" % code))
        if response.get("code") == "version_conflict" or kind == "load":
            _reset_profile()
        return
    if kind == "register":
        token.text = str(response["token"])
        _show_profile(response["player"])
        status.text = "Игрок создан. Ключ можно скопировать."
    else:
        _show_profile(response)
        status.text = "Награда сохранена." if kind == "quest" else "Сохранение загружено."


func _show_profile(profile: Dictionary) -> void:
    revision = int(profile["revision"])
    summary.text = "%s   Уровень %d   Опыт %d   Монеты %d   Версия %d" % [
        profile["handle"], profile["level"], profile["xp"], profile["coins"], revision]
    var names := PackedStringArray()
    for item in profile["inventory"]:
        names.append("%s × %d" % [item, profile["inventory"][item]])
    inventory.text = "Инвентарь: " + (", ".join(names) if not names.is_empty() else "пусто")
    _refresh_controls()
