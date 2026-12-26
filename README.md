# Strata profile switcher

The switcher uses Python 3.8 or later and runs on the Linux host that manages
`strata.service`. It uses only the Python standard library.

Open [strata-switcher.html](strata-switcher.html) directly in a browser to preview
the page. The preview shows a sample boot default and disables the action
buttons. The server uses the same file with live values and enabled buttons.

On the Strata host, stop any foreground copy of the switcher with `Ctrl+C`
to free port 9000. Then install and enable the switcher's systemd service
from this directory.

```sh
sudo install -m 0755 server.py /usr/local/sbin/strata-switcher.py
sudo install -m 0644 strata-switcher.html /usr/local/sbin/strata-switcher.html
sudo install -m 0644 strata-switcher.service /etc/systemd/system/strata-switcher.service
sudo systemctl daemon-reload
sudo systemctl enable --now strata-switcher.service
```

This starts the switcher now and enables it at boot. Check it with
`systemctl status strata-switcher.service`.

Open [http://127.0.0.1:9000/](http://127.0.0.1:9000/). For access from another
machine, forward the port over SSH and open the same URL on that machine.

```sh
ssh -N -L 9000:127.0.0.1:9000 richard@STRATA_HOST
```

- **Load profile** applies the selection through a runtime systemd drop-in
  and restarts Strata. The override lasts until the host reboots. If the
  unit file doesn't exist yet, the first load also saves the selected
  profile as the boot default.
- **Set boot default** writes the unit to `/etc/systemd/system/strata.service`
  without restarting Strata. An override applied by **Load profile** remains
  in effect until reboot.

If this is a new Strata unit, enable it once after saving a default so
systemd starts it at boot.

```sh
sudo systemctl enable strata.service
```
