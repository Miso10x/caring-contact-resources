"""Caring Contact Resource Finder: a password-protected resource search for volunteers.

Two shared passwords, both set as environment variables and never in source:
  VOLUNTEER_PASSWORD  search and read everything
  ADMIN_PASSWORD      also add, edit and delete (the Manage panel)
Every route except /login and /healthz requires one of them.
"""
import hmac
import json
import os
import re
import time
from datetime import timedelta
from urllib.parse import urlencode

from flask import Flask, jsonify, redirect, render_template_string, request, send_from_directory, session

import chat
import store

MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60
MAX_DOC_BYTES = 64 * 1024
DOC_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")

app = Flask(__name__, static_folder=None)
app.secret_key = os.environ.get("SESSION_SECRET") or os.urandom(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_INSECURE") != "1",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    MAX_CONTENT_LENGTH=MAX_DOC_BYTES,
)
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

_failures = {}  # ip -> (count, first_failure_time)


def client_ip():
    fwd = request.headers.get("X-Forwarded-For", "")
    return fwd.split(",")[0].strip() or request.remote_addr or "?"


def locked_out(ip):
    count, since = _failures.get(ip, (0, 0))
    if count >= MAX_ATTEMPTS and time.time() - since < LOCKOUT_SECONDS:
        return True
    if time.time() - since >= LOCKOUT_SECONDS:
        _failures.pop(ip, None)
    return False


def check_password(given):
    """Return 'admin', 'volunteer' or None. Fails closed when a password is unset."""
    given = (given or "").encode()
    admin = os.environ.get("ADMIN_PASSWORD", "").encode()
    volunteer = os.environ.get("VOLUNTEER_PASSWORD", "").encode()
    if admin and hmac.compare_digest(given, admin):
        return "admin"
    if volunteer and hmac.compare_digest(given, volunteer):
        return "volunteer"
    return None


def role():
    return session.get("role")


LINK_PARAM = "pw"


def _without_link_password():
    """The address the visitor asked for, minus the password, so it never stays in the address bar."""
    rest = [(k, v) for k, v in request.args.items(multi=True) if k != LINK_PARAM]
    path = "/" if request.path == "/login" else request.path
    return path + ("?" + urlencode(rest) if rest else "")


def sign_in_from_link():
    """Let a link carry the volunteer password (?pw=...), so the Hub link opens the tool directly.

    Only the volunteer password works this way. The staff password must be typed, never put in a link.
    """
    given = request.args.get(LINK_PARAM)
    if given is None or request.method != "GET" or request.path.startswith("/api/"):
        return None
    if role() in ("admin", "volunteer"):
        return redirect(_without_link_password())
    ip = client_ip()
    if locked_out(ip):
        return render_template_string(LOGIN_PAGE, error="Too many wrong tries. Wait 15 minutes, then try again."), 429
    who = check_password(given)
    if who == "volunteer":
        _failures.pop(ip, None)
        session.clear()
        session.permanent = True
        session["role"] = "volunteer"
        return redirect(_without_link_password())
    if who == "admin":
        return render_template_string(LOGIN_PAGE, error="The staff password can't be used in a link. Type it here."), 403
    count, since = _failures.get(ip, (0, time.time()))
    _failures[ip] = (count + 1, since)
    return render_template_string(LOGIN_PAGE, error="The password in that link isn't right. Type it here, or ask Caring Contact staff."), 401


@app.after_request
def keep_addresses_private(resp):
    # Stops the browser from passing this site's address (which may briefly hold ?pw=) to any site a volunteer clicks through to.
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    return resp


@app.before_request
def require_login():
    from_link = sign_in_from_link()
    if from_link is not None:
        return from_link
    if request.path in ("/login", "/healthz", "/favicon.svg", "/favicon.ico"):
        return None
    if role() in ("admin", "volunteer"):
        return None
    if request.path.startswith("/api/"):
        return jsonify(error="Please sign in again."), 401
    return redirect("/login")


@app.get("/favicon.svg")
def favicon():
    return send_from_directory(STATIC, "favicon.svg", mimetype="image/svg+xml", max_age=86400)


@app.get("/favicon.ico")
def favicon_ico():
    return redirect("/favicon.svg")


@app.get("/healthz")
def healthz():
    return "ok", 200


LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>Sign in · Caring Contact Resource Finder</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Libre+Baskerville:wght@700&family=Montserrat:wght@400;500;600;700&display=swap">
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#F3F4F2;color:#1D1D1B;font:16px/1.5 Montserrat,system-ui,sans-serif;padding:16px;box-sizing:border-box}
form{background:#fff;border-top:3px solid #00A396;border-radius:4px;padding:32px 28px;max-width:380px;width:100%;display:grid;gap:16px;box-shadow:0 2px 12px rgba(0,0,0,.06)}
small{font:700 12px Montserrat,system-ui,sans-serif;color:#00A396;letter-spacing:.08em;text-transform:uppercase}
h1{font:700 30px/1.1 "Libre Baskerville",Georgia,serif;margin:4px 0 0}
label{font-weight:600;display:grid;gap:6px;font-size:14px}
input{font:inherit;border:1px solid #DCDFDC;border-radius:999px;padding:11px 16px}
input:focus{outline:3px solid #00A39655;border-color:#00A396}
button{font:600 15px Montserrat,system-ui,sans-serif;background:#00857B;color:#fff;border:0;border-radius:999px;padding:12px;cursor:pointer}
.err{color:#A3281A;margin:0;font-weight:600}
p{margin:0;color:#5E625F;font-size:13px}
</style></head><body>
<form method="post" action="/login">
<div><small>Caring Contact · NJ</small><h1>Resource Finder</h1></div>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
<label for="password">Password<input id="password" name="password" type="password" autocomplete="current-password" autofocus required></label>
<button type="submit">Sign in</button>
<p>For Caring Contact volunteers and staff. Ask Caring Contact staff if you need the password.</p>
</form></body></html>"""


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template_string(LOGIN_PAGE, error=None)
    ip = client_ip()
    if locked_out(ip):
        return render_template_string(LOGIN_PAGE, error="Too many wrong tries. Wait 15 minutes, then try again."), 429
    if not (os.environ.get("VOLUNTEER_PASSWORD") or os.environ.get("ADMIN_PASSWORD")):
        return render_template_string(LOGIN_PAGE, error="Sign-in isn't set up yet. Please tell Caring Contact staff."), 503
    who = check_password(request.form.get("password"))
    if not who:
        count, since = _failures.get(ip, (0, time.time()))
        _failures[ip] = (count + 1, since)
        return render_template_string(LOGIN_PAGE, error="That password isn't right. Check it and try again."), 401
    _failures.pop(ip, None)
    session.clear()
    session.permanent = True
    session["role"] = who
    return redirect("/")


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.get("/")
def index():
    resp = send_from_directory(STATIC, "index.html")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/me")
def me():
    return jsonify(role=role())


@app.get("/api/data")
def data():
    resp = jsonify(store.all_docs(include_admin=role() == "admin"))
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _check_write(collection, doc_id):
    if role() != "admin":
        return jsonify(error="Only staff can make changes."), 403
    # A JSON content type cannot be sent cross-site without a CORS preflight, which this app never grants.
    if request.method == "PUT" and not request.is_json:
        return jsonify(error="Expected JSON."), 415
    if request.headers.get("X-Requested-With") != "fetch":
        return jsonify(error="Missing request header."), 400
    if collection not in store.COLLECTIONS or not DOC_ID.match(doc_id):
        return jsonify(error="Unknown item."), 404
    return None


@app.put("/api/<collection>/<doc_id>")
def put_doc(collection, doc_id):
    bad = _check_write(collection, doc_id)
    if bad:
        return bad
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Expected a JSON object."), 400
    store.put(collection, doc_id, body)
    return jsonify(ok=True)


@app.delete("/api/<collection>/<doc_id>")
def delete_doc(collection, doc_id):
    bad = _check_write(collection, doc_id)
    if bad:
        return bad
    store.delete(collection, doc_id)
    return jsonify(ok=True)


@app.get("/api/backup")
def backup():
    if role() != "admin":
        return jsonify(error="Only staff can download a backup."), 403
    body = json.dumps(store.export(), ensure_ascii=False, indent=1)
    name = "resource-finder-backup-" + time.strftime("%Y-%m-%d") + ".json"
    return app.response_class(body, mimetype="application/json", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


def _check_staff_post():
    if role() != "admin":
        return jsonify(error="Only staff can use the assistant."), 403
    if not request.is_json or request.headers.get("X-Requested-With") != "fetch":
        return jsonify(error="Expected JSON."), 400
    return None


@app.get("/api/assistant")
def assistant_status():
    if role() != "admin":
        return jsonify(error="Only staff can use the assistant."), 403
    return jsonify(enabled=bool(os.environ.get("ANTHROPIC_API_KEY")))


@app.post("/api/assistant")
def assistant():
    bad = _check_staff_post()
    if bad:
        return bad
    body = request.get_json(silent=True) or {}
    text = str(body.get("message", "")).strip()
    if not text:
        return jsonify(error="Type what you would like to change."), 400
    chat_id = body.get("chat_id") if isinstance(body.get("chat_id"), str) else None
    try:
        return jsonify(chat.converse(chat_id, text))
    except chat.NotConfigured:
        return jsonify(error="The assistant isn't switched on yet. It needs an Anthropic API key in the website's settings."), 503
    except Exception:
        app.logger.exception("assistant failed")
        return jsonify(error="The assistant couldn't finish just now. Nothing more was changed. Please try again in a minute."), 502


@app.post("/api/assistant/undo")
def assistant_undo():
    bad = _check_staff_post()
    if bad:
        return bad
    batch = (request.get_json(silent=True) or {}).get("batch")
    if not isinstance(batch, str) or not batch:
        return jsonify(error="Nothing to undo."), 400
    return jsonify(restored=store.undo_batch(batch))


store.seed_if_empty()
store.migrate()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
