"""Local web controls for the Strata systemd service."""

import hmac
import os
import re
import secrets
import subprocess
import tempfile
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

PROFILES = ("qwen4-35b-a3b", "muse-glimmer-1-5-30b")
UNIT = Path("/etc/systemd/system/strata.service")
OVERRIDE = Path("/run/systemd/system/strata.service.d/99-strata-switcher.conf")
EXEC_START = (
    "ExecStart=/home/richard/.local/bin/strata serve --profile {profile} "
    "--host 0.0.0.0 --port 8080"
)
UNIT_TEXT = """[Unit]
Description=Strata inference server

[Service]
User=richard
WorkingDirectory=/home/richard
{exec_start}
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
"""
CHANGE_LOCK = threading.Lock()


def read_config(path):
    if path.is_symlink():
        raise OSError(f"{path} is a symbolic link. Use a regular unit file.")
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def configured_profile(contents):
    match = re.search(rb"^ExecStart=.*?\s--profile\s+([^\s]+)", contents or b"", re.M)
    return match[1].decode("utf-8", errors="replace") if match else None


def write_config(path, contents):
    if contents is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".", delete=False)
    temporary = Path(file.name)
    try:
        with file:
            file.write(contents)
            os.fchmod(file.fileno(), 0o644)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def systemctl(*args, check=True):
    return subprocess.run(
        ["/usr/bin/systemctl", *args],
        check=check,
        capture_output=True,
        text=True,
        timeout=120,
    )


def change_profile(action, profile):
    if action not in ("load", "default") or profile not in PROFILES:
        raise ValueError("Choose a listed profile and a valid action.")

    with CHANGE_LOCK:
        base = read_config(UNIT)
        exec_start = EXEC_START.format(profile=profile)
        if action == "default" or base is None:
            path, previous = UNIT, base
            contents = UNIT_TEXT.format(exec_start=exec_start)
        else:
            path, previous = OVERRIDE, read_config(OVERRIDE)
            contents = f"[Service]\nExecStart=\n{exec_start}\n"

        was_active = action == "load" and (
            systemctl("is-active", "--quiet", UNIT.name, check=False).returncode == 0
        )
        write_config(path, contents.encode())
        restart_attempted = False
        try:
            systemctl("daemon-reload")
            if action == "load":
                restart_attempted = True
                systemctl("restart", UNIT.name)
        except (OSError, subprocess.SubprocessError) as error:
            try:
                write_config(path, previous)
                systemctl("daemon-reload")
                if restart_attempted and was_active:
                    systemctl("restart", UNIT.name)
            except (OSError, subprocess.SubprocessError) as rollback_error:
                raise RuntimeError(
                    f"{error}. Recovery failed: {rollback_error}"
                ) from error
            raise

    if action == "default":
        return f"Saved {profile} as the boot default."
    if base is None:
        return f"Strata restarted with {profile}. It is also the boot default."
    return f"Strata restarted with {profile}."


PAGE = Path(__file__).with_name("strata-switcher.html").read_text(encoding="utf-8")
PAGE_SLOTS = re.compile(r"<!-- slot:(\w+) -->.*?<!-- /slot -->", re.S)


class ProfileHandler(BaseHTTPRequestHandler):
    form_token = secrets.token_urlsafe(32)

    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def check_route(self):
        if self.path != "/":
            self.send_error(404)
            return False
        return True

    def show_page(self, status=200, message="", selected=None):
        try:
            with CHANGE_LOCK:
                default = configured_profile(read_config(UNIT))
                override = configured_profile(read_config(OVERRIDE))
        except OSError as error:
            default = override = "Unavailable"
            status = 500
            message = str(error)
        selected = selected or override or default
        options = "".join(
            f'<option value="{profile}"{" selected" if profile == selected else ""}>'
            f"{profile}</option>"
            for profile in PROFILES
        )
        notice = ""
        if message:
            style = "notice error" if status >= 400 else "notice"
            role = "alert" if status >= 400 else "status"
            notice = f'<p class="{style}" role="{role}">{escape(message)}</p>'
        script_nonce = secrets.token_urlsafe(24)
        slots = {
            "default": escape(default or "Not set"),
            "override": escape(override or "None"),
            "options": options,
            "token": f'<input type="hidden" name="token" value="{self.form_token}">',
            "notice": notice,
        }
        page = PAGE_SLOTS.sub(lambda match: slots[match[1]], PAGE)
        page = page.replace("<button data-preview disabled ", "<button ")
        body = page.replace("<script data-shutdown-confirm>", f'<script nonce="{script_nonce}">').encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{script_nonce}'; "
            "form-action 'self'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.check_route():
            self.show_page()

    def do_POST(self):
        if not self.check_route():
            return
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self.send_error(415)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2048 or "Transfer-Encoding" in self.headers:
                raise ValueError
            fields = parse_qs(
                self.rfile.read(length).decode("ascii"),
                strict_parsing=True,
                max_num_fields=3,
            )
            (token,) = fields["token"]
            (action,) = fields["action"]
            profile = None
            if action != "shutdown":
                (profile,) = fields["profile"]
        except (KeyError, ValueError):
            self.send_error(400, "Invalid form.")
            return
        if not hmac.compare_digest(token.encode(), self.form_token.encode()):
            self.send_error(403, "Reload the profile page and try again.")
            return
        try:
            if action == "shutdown":
                systemctl("poweroff")
                message = "Shutdown requested."
            else:
                message = change_profile(action, profile)
        except ValueError as error:
            self.show_page(400, str(error))
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            detail = getattr(error, "stderr", None) or str(error)
            self.show_page(500, detail.strip(), profile)
        else:
            self.show_page(message=message, selected=profile)


def main():
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        raise SystemExit("Run this server as root on the Strata systemd host.")
    with ThreadingHTTPServer(("0.0.0.0", 9000), ProfileHandler) as server:
        print("Strata profile switcher listening on all IPv4 interfaces at port 9000", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
