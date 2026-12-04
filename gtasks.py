#!/usr/bin/env python3
"""Multi-account Google Tasks CLI helper for the omalauncher Google Calendar widget.

Uses only the Python standard library (OAuth2 Desktop flow + Tasks REST API).
Config/tokens live in ~/.config/owl-gtasks/accounts.json, offline cache in ~/.cache/owl-gcal/tasks.json.
"""

import glob
import http.server
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

CONFIG_DIR = os.path.expanduser("~/.config/owl-gtasks")
CLIENT_SECRET_PATH = os.path.join(CONFIG_DIR, "client_secret.json")
LEGACY_TOKEN_PATH = os.path.join(CONFIG_DIR, "token.json")
ACCOUNTS_PATH = os.path.join(CONFIG_DIR, "accounts.json")
CACHE_DIR = os.path.expanduser("~/.cache/owl-gcal")
CACHE_PATH = os.path.join(CACHE_DIR, "tasks.json")

SCOPE = "https://www.googleapis.com/auth/tasks"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
TASKS_API = "https://tasks.googleapis.com/tasks/v1"
PALETTE_LEN = 8
# Default color order for new task accounts (cyan, yellow, magenta, orange, blue, green, accent, red)
DEFAULT_COLORS = [5, 6, 3, 4, 1, 2, 0, 7]


def ensure_dirs():
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    os.makedirs(CACHE_DIR, exist_ok=True)


def write_secret_json(path, data):
    ensure_dirs()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def load_accounts():
    ensure_dirs()
    if os.path.exists(ACCOUNTS_PATH):
        with open(ACCOUNTS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    # Auto-migrate legacy single-account token.json if present
    if os.path.exists(LEGACY_TOKEN_PATH):
        try:
            with open(LEGACY_TOKEN_PATH, "r", encoding="utf-8") as f:
                tok = json.load(f)
            acc = dict(tok, name=tok.get("name") or "основной", color=tok.get("color", DEFAULT_COLORS[0]))
            save_accounts([acc])
            return [acc]
        except Exception:
            pass
    return []


def save_accounts(accounts):
    write_secret_json(ACCOUNTS_PATH, accounts)


def find_account(accounts, name=None):
    if not accounts:
        return None
    if not name:
        return accounts[0]
    for acc in accounts:
        if acc.get("name") == name:
            return acc
    return None


def load_client_config(path=CLIENT_SECRET_PATH):
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    cfg = raw.get("installed") or raw.get("web") or raw
    client_id = cfg.get("client_id")
    client_secret = cfg.get("client_secret")
    if not client_id or not client_secret:
        raise ValueError("client_secret.json must contain client_id and client_secret")
    return client_id, client_secret


def http_json(url, method="GET", headers=None, body=None, form=None, timeout=20):
    hdrs = {"User-Agent": "omalauncher-gtasks"}
    if headers:
        hdrs.update(headers)
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")
            parsed = json.loads(err_body)
            msg = parsed.get("error_description") or (
                parsed.get("error", {}).get("message")
                if isinstance(parsed.get("error"), dict)
                else parsed.get("error")
            )
            if msg:
                raise RuntimeError(f"HTTP {e.code}: {msg}") from e
        except RuntimeError:
            raise
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code}: {err_body[:160] or e.reason}") from e


def get_access_token(accounts, acc, timeout=20):
    if acc.get("access_token") and acc.get("expires_at", 0) > time.time() + 60:
        return acc["access_token"]
    refresh_token = acc.get("refresh_token")
    client_id = acc.get("client_id")
    client_secret = acc.get("client_secret")
    if (not client_id or not client_secret) and os.path.exists(CLIENT_SECRET_PATH):
        client_id, client_secret = load_client_config()
    if not refresh_token or not client_id or not client_secret:
        raise RuntimeError("Нет refresh_token; повторите auth")
    res = http_json(
        TOKEN_URL,
        method="POST",
        form={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=timeout,
    )
    acc["access_token"] = res["access_token"]
    acc["expires_at"] = time.time() + int(res.get("expires_in", 3600))
    acc["client_id"] = client_id
    acc["client_secret"] = client_secret
    save_accounts(accounts)
    return acc["access_token"]


def api_get(token, path, params=None, timeout=20):
    url = TASKS_API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return http_json(url, headers={"Authorization": f"Bearer {token}"}, timeout=timeout)


def api_req(token, method, path, body=None):
    url = TASKS_API + path
    return http_json(
        url,
        method=method,
        headers={"Authorization": f"Bearer {token}"},
        body=body,
    )


def notify_widget():
    try:
        subprocess.run(
            ["owl-send", "market-cipriandrei10-google-calendar.owl", "refresh"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass


def cmd_auth(args):
    ensure_dirs()
    acc_name = None
    secret_src = None
    for a in args:
        expanded = os.path.expanduser(a)
        if a.endswith(".json") or os.path.isfile(expanded):
            secret_src = expanded
        elif acc_name is None:
            acc_name = a.strip()

    if secret_src:
        if not os.path.exists(secret_src):
            print(f"Файл не найден: {secret_src}", file=sys.stderr)
            return 1
        shutil.copyfile(secret_src, CLIENT_SECRET_PATH)
        os.chmod(CLIENT_SECRET_PATH, 0o600)
    elif not os.path.exists(CLIENT_SECRET_PATH):
        candidates = sorted(
            glob.glob(os.path.expanduser("~/Downloads/client_secret*.json"))
            + glob.glob("/sdcard/Download/client_secret*.json"),
            key=os.path.getmtime,
            reverse=True,
        )
        if candidates:
            shutil.copyfile(candidates[0], CLIENT_SECRET_PATH)
            os.chmod(CLIENT_SECRET_PATH, 0o600)
            print(f"Найден и скопирован файл: {candidates[0]}")
        else:
            print(
                f"Не найден {CLIENT_SECRET_PATH}.\n"
                "Скачайте OAuth JSON (Desktop app) из Google Cloud Console и запустите:\n"
                "  python3 ~/.config/owl-gtasks/gtasks.py auth <имя_аккаунта> /путь/к/client_secret.json",
                file=sys.stderr,
            )
            return 1

    accounts = load_accounts()
    if not acc_name:
        default_name = f"аккаунт {len(accounts) + 1}" if accounts else "основной"
        if sys.stdin.isatty():
            try:
                entered = input(f"Имя аккаунта [{default_name}]: ").strip()
                acc_name = entered or default_name
            except EOFError:
                acc_name = default_name
        else:
            acc_name = default_name

    client_id, client_secret = load_client_config()

    result = {"code": None, "error": None}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in qs:
                result["code"] = qs["code"][0]
                body = (
                    "<html><meta charset='utf-8'><body style='font-family:sans-serif;padding:2em'>"
                    f"<h2>Готово!</h2><p>Аккаунт «{acc_name}» подключён. Можно закрыть вкладку и вернуться в терминал.</p>"
                    "</body></html>"
                )
            else:
                result["error"] = qs.get("error", ["unknown"])[0]
                body = (
                    "<html><meta charset='utf-8'><body style='font-family:sans-serif;padding:2em'>"
                    f"<h2>Ошибка авторизации</h2><p>{result['error']}</p></body></html>"
                )
            raw = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, fmt, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}"

    auth_params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "select_account consent",
    }
    url = AUTH_URL + "?" + urllib.parse.urlencode(auth_params)
    print(f"Подключение аккаунта «{acc_name}». Откройте ссылку в браузере:\n")
    print(url)
    print("\nОжидание подтверждения...")
    try:
        subprocess.Popen(
            ["xdg-open", url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass

    server.timeout = 300
    while result["code"] is None and result["error"] is None:
        server.handle_request()
    server.server_close()

    if result["error"]:
        print(f"Ошибка авторизации: {result['error']}", file=sys.stderr)
        return 1

    tok = http_json(
        TOKEN_URL,
        method="POST",
        form={
            "code": result["code"],
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    if not tok.get("refresh_token"):
        print(
            "Предупреждение: Google не вернул refresh_token. "
            "Если авторизация перестанет работать через час, отзовите доступ в аккаунте Google и повторите auth.",
            file=sys.stderr,
        )

    existing = find_account(accounts, acc_name)
    color = (
        existing.get("color", DEFAULT_COLORS[0])
        if existing
        else DEFAULT_COLORS[len(accounts) % len(DEFAULT_COLORS)]
    )
    entry = {
        "name": acc_name,
        "color": color,
        "access_token": tok["access_token"],
        "refresh_token": tok.get("refresh_token") or (existing.get("refresh_token", "") if existing else ""),
        "expires_at": time.time() + int(tok.get("expires_in", 3600)),
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if existing:
        accounts = [entry if a.get("name") == acc_name else a for a in accounts]
    else:
        accounts.append(entry)
    save_accounts(accounts)

    lists = api_get(entry["access_token"], "/users/@me/lists", {"maxResults": 100}).get("items", [])
    print(f"Успешно! Аккаунт «{acc_name}» подключён. Списков задач: {len(lists)}")
    for lst in lists:
        print(f"  - {lst.get('title', '(без названия)')}")

    notify_widget()
    return 0


def cmd_list(args):
    ensure_dirs()
    today_iso = datetime.now(timezone.utc).astimezone().date().isoformat()
    accounts = load_accounts()
    if not accounts:
        print(json.dumps({"configured": False, "error": "", "accounts": [], "tasks": []}, ensure_ascii=False))
        return 0

    prev_cache = {}
    if os.path.exists(CACHE_PATH):
        try:
            prev_cache = json.load(open(CACHE_PATH, "r", encoding="utf-8"))
        except Exception:
            prev_cache = {}
    prev_tasks = prev_cache.get("tasks", [])

    all_tasks = []
    acc_summaries = []
    any_err = ""
    any_fresh = False
    offline_msg = ""
    deadline = time.monotonic() + 20.0

    for acc in accounts:
        name = acc.get("name", "аккаунт")
        color = int(acc.get("color", 5)) % PALETTE_LEN
        acc_tasks = []
        acc_err = ""
        try:
            if offline_msg:
                raise urllib.error.URLError(offline_msg)
            rem = deadline - time.monotonic()
            if rem <= 1.0:
                raise TimeoutError("request budget exceeded")
            req_timeout = min(8.0, rem)
            token = get_access_token(accounts, acc, timeout=req_timeout)
            lists_resp = api_get(token, "/users/@me/lists", {"maxResults": 100}, timeout=req_timeout)
            for l in lists_resp.get("items", []):
                list_id = l["id"]
                list_title = l.get("title", "Задачи")
                page_token = None
                while True:
                    rem = deadline - time.monotonic()
                    if rem <= 1.0:
                        raise TimeoutError("request budget exceeded")
                    params = {
                        "showCompleted": "false",
                        "showHidden": "false",
                        "maxResults": 100,
                    }
                    if page_token:
                        params["pageToken"] = page_token
                    resp = api_get(
                        token,
                        f"/lists/{urllib.parse.quote(list_id)}/tasks",
                        params,
                        timeout=min(8.0, rem),
                    )
                    for item in resp.get("items", []):
                        if item.get("status") == "completed" or item.get("deleted") or item.get("hidden"):
                            continue
                        title = (item.get("title") or "").strip()
                        if not title:
                            continue
                        due_raw = item.get("due") or ""
                        due = due_raw[:10] if len(due_raw) >= 10 else ""
                        acc_tasks.append(
                            {
                                "id": item["id"],
                                "listId": list_id,
                                "list": list_title,
                                "account": name,
                                "color": color,
                                "title": title,
                                "notes": (item.get("notes") or "").strip(),
                                "due": due,
                                "overdue": bool(due and due < today_iso),
                            }
                        )
                    page_token = resp.get("nextPageToken")
                    if not page_token:
                        break
            any_fresh = True
        except Exception as e:
            msg = str(e)[:100]
            if not offline_msg and isinstance(e, (urllib.error.URLError, TimeoutError, OSError)) and not isinstance(e, urllib.error.HTTPError):
                offline_msg = msg
            cached_for_acc = [
                dict(t, color=color, overdue=bool(t.get("due") and t["due"] < today_iso))
                for t in prev_tasks
                if t.get("account") == name
            ]
            if cached_for_acc:
                acc_tasks = cached_for_acc
                acc_err = f"offline, cached ({msg})"
            else:
                acc_err = msg
            if not any_err:
                any_err = f"{name}: {acc_err}"

        all_tasks.extend(acc_tasks)
        acc_summaries.append({"name": name, "color": color, "count": len(acc_tasks), "error": acc_err})

    all_tasks.sort(key=lambda t: (0 if t["due"] else 1, t["due"] or "9999-99-99", t["title"].lower()))
    out = {"configured": True, "error": any_err, "accounts": acc_summaries, "tasks": all_tasks}
    if any_fresh:
        try:
            tmp = CACHE_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False)
            os.replace(tmp, CACHE_PATH)
        except Exception:
            pass
    print(json.dumps(out, ensure_ascii=False))
    return 0


def cmd_complete(args):
    if len(args) < 3:
        print("ERR missing account/listId/taskId")
        return 1
    acc_name, list_id, task_id = args[0], args[1], args[2]
    try:
        accounts = load_accounts()
        acc = find_account(accounts, acc_name)
        if not acc:
            print(f"ERR аккаунт не найден: {acc_name}")
            return 1
        token = get_access_token(accounts, acc)
        api_req(
            token,
            "PATCH",
            f"/lists/{urllib.parse.quote(list_id)}/tasks/{urllib.parse.quote(task_id)}",
            {"status": "completed"},
        )
        if os.path.exists(CACHE_PATH):
            try:
                cached = json.load(open(CACHE_PATH, "r", encoding="utf-8"))
                cached["tasks"] = [
                    t for t in cached.get("tasks", [])
                    if not (t.get("account") == acc_name and t.get("id") == task_id and t.get("listId") == list_id)
                ]
                with open(CACHE_PATH, "w", encoding="utf-8") as f:
                    json.dump(cached, f, ensure_ascii=False)
            except Exception:
                pass
        print("OK")
        return 0
    except Exception as e:
        print(f"ERR {str(e)[:120]}")
        return 1


def parse_due(raw):
    s = (raw or "").strip().lower()
    if not s:
        return None
    today = datetime.now(timezone.utc).astimezone().date()
    if s in ("today", "сегодня"):
        return today.isoformat() + "T00:00:00.000Z"
    if s in ("tomorrow", "tmrw", "завтра"):
        return (today + timedelta(days=1)).isoformat() + "T00:00:00.000Z"
    if s in ("послезавтра",):
        return (today + timedelta(days=2)).isoformat() + "T00:00:00.000Z"
    try:
        d = date.fromisoformat(s)
        return d.isoformat() + "T00:00:00.000Z"
    except ValueError:
        raise ValueError("дата должна быть ГГГГ-ММ-ДД, сегодня или завтра")


def cmd_add(args):
    if not args or not args[0].strip():
        print("ERR введите название задачи")
        return 1
    title = args[0].strip()
    due_arg = args[1] if len(args) > 1 else ""
    acc_name = args[2].strip() if len(args) > 2 else ""
    list_id = args[3].strip() if len(args) > 3 and args[3].strip() else "@default"
    try:
        accounts = load_accounts()
        acc = find_account(accounts, acc_name or None)
        if not acc:
            print("ERR Google Tasks не подключён")
            return 1
        token = get_access_token(accounts, acc)
        body = {"title": title}
        due_rfc = parse_due(due_arg)
        if due_rfc:
            body["due"] = due_rfc
        res = api_req(
            token,
            "POST",
            f"/lists/{urllib.parse.quote(list_id)}/tasks",
            body,
        )
        print("OK", res.get("id", ""))
        return 0
    except Exception as e:
        print(f"ERR {str(e)[:120]}")
        return 1


def cmd_color(args):
    if len(args) < 2:
        print("ERR missing account/color")
        return 1
    acc_name = args[0]
    try:
        color = int(args[1]) % PALETTE_LEN
    except ValueError:
        print("ERR invalid color")
        return 1
    accounts = load_accounts()
    acc = find_account(accounts, acc_name)
    if not acc:
        print(f"ERR аккаунт не найден: {acc_name}")
        return 1
    acc["color"] = color
    save_accounts(accounts)
    if os.path.exists(CACHE_PATH):
        try:
            cached = json.load(open(CACHE_PATH, "r", encoding="utf-8"))
            for a in cached.get("accounts", []):
                if a.get("name") == acc_name:
                    a["color"] = color
            for t in cached.get("tasks", []):
                if t.get("account") == acc_name:
                    t["color"] = color
            with open(CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(cached, f, ensure_ascii=False)
        except Exception:
            pass
    print("OK")
    return 0


def cmd_remove(args):
    if not args:
        print("ERR missing account")
        return 1
    acc_name = args[0]
    accounts = load_accounts()
    kept = [a for a in accounts if a.get("name") != acc_name]
    save_accounts(kept)
    if os.path.exists(CACHE_PATH):
        try:
            cached = json.load(open(CACHE_PATH, "r", encoding="utf-8"))
            cached["accounts"] = [a for a in cached.get("accounts", []) if a.get("name") != acc_name]
            cached["tasks"] = [t for t in cached.get("tasks", []) if t.get("account") != acc_name]
            with open(CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(cached, f, ensure_ascii=False)
        except Exception:
            pass
    print("OK")
    return 0


def main():
    if len(sys.argv) < 2:
        print("Usage: gtasks.py <auth|list|complete|add|color|remove> [args...]", file=sys.stderr)
        return 1
    cmd = sys.argv[1]
    rest = sys.argv[2:]
    if cmd == "auth":
        return cmd_auth(rest)
    if cmd == "list":
        return cmd_list(rest)
    if cmd == "complete":
        return cmd_complete(rest)
    if cmd == "add":
        return cmd_add(rest)
    if cmd == "color":
        return cmd_color(rest)
    if cmd == "remove":
        return cmd_remove(rest)
    print(f"Unknown command: {cmd}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
