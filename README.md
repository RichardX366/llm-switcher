# Strata profile switcher

Open [strata-switcher.html](strata-switcher.html) directly in a browser to preview
the page. The preview shows a sample boot default and disables the action
buttons. The server uses the same file with live values and enabled buttons.

## Installation

Run these commands from this directory on the Linux host that manages
`strata.service`. Stop any foreground copy of the switcher with `Ctrl+C`
first to free port 9000.

```sh
sudo install -m 0755 server.py /usr/local/sbin/strata-switcher.py
sudo install -m 0644 strata-switcher.html /usr/local/sbin/strata-switcher.html
sudo install -m 0644 strata-switcher.service /etc/systemd/system/strata-switcher.service
sudo systemctl daemon-reload
sudo systemctl enable --now strata-switcher.service
```

This starts the switcher now and enables it at boot. Check it with
`systemctl status strata-switcher.service`.

## Usage

The switcher listens on all IPv4 interfaces on port 9000. On the Strata host,
open [http://127.0.0.1:9000/](http://127.0.0.1:9000/). From another device, use
the host's reachable IPv4 address or hostname on port 9000, including its
Tailscale IP or MagicDNS name.

- **Load profile** applies the selection through a runtime systemd drop-in
  and restarts Strata. The override lasts until the host reboots. If the
  unit file doesn't exist yet, the first load also saves the selected
  profile as the boot default.
- **Set boot default** writes the unit to `/etc/systemd/system/strata.service`
  without restarting Strata. An override applied by **Load profile** remains
  in effect until reboot.
- **Shut down host** asks for browser confirmation, then powers off the entire
  Strata host.

If this is a new Strata unit, enable it once after saving a default so
systemd starts it at boot.

```sh
sudo systemctl enable strata.service
```

## Cleanup

On the Strata host, stop and disable the switcher, remove its installed files
and runtime profile override, then reload systemd.

```sh
sudo systemctl disable --now strata-switcher.service
sudo rm -f /etc/systemd/system/strata-switcher.service \
  /etc/strata-switcher.conf \
  /usr/local/sbin/strata-switcher.py \
  /usr/local/sbin/strata-switcher.html \
  /run/systemd/system/strata.service.d/99-strata-switcher.conf
sudo systemctl daemon-reload
```

The saved boot default stays in `/etc/systemd/system/strata.service` and
applies the next time Strata starts. To switch to it immediately, restart
Strata with `sudo systemctl restart strata.service`.
