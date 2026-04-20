Instrukcja: automatyczne podłączanie RPi do Tailscale (auth key)

1) W panelu Tailscale (https://login.tailscale.com) -> Admin Console -> Machines -> Keys
   - Utwórz "Reusable" auth key lub jednorazowy.
   - Skopiuj wygenerowany klucz (zaczyna się od `tskey-auth-...`).

2) Na Raspberry Pi (bezpiecznie skopiuj klucz):

   # na komputerze lokalnym
   scp ./tskey-auth-xxxxx pi@raspberrypi:/tmp/tailscale-auth

   # na RPi zaloguj się i przenieś do chronionego miejsca (tylko root)
   sudo mkdir -p /etc/tailscale
   sudo mv /tmp/tailscale-auth /etc/tailscale/authkey
   sudo chmod 600 /etc/tailscale/authkey

3) Skopiuj skrypt i jednostkę systemd na RPi (przykład):

   sudo cp server/tools/tailscale_autoconfig.sh /usr/local/bin/tailscale_autoconfig.sh
   sudo chmod 700 /usr/local/bin/tailscale_autoconfig.sh
   sudo cp server/tools/tailscale-autoconfig.service /etc/systemd/system/tailscale-autoconfig.service

4) Włącz usługę przy starcie i uruchom ręcznie pierwszy raz:

   sudo systemctl daemon-reload
   sudo systemctl enable --now tailscale-autoconfig.service

5) Po poprawnym uruchomieniu:
   - Skrypt usunie plik `/etc/tailscale/authkey` (jeśli istniał)
   - Skrypt utworzy `/var/lib/tailscale_autoconfig.done` aby nie wykonywać konfiguracji ponownie

6) Alternatywa (bez pliku):
   - Możesz uruchomić ręcznie z env variable (jednorazowo):

     sudo TAILSCALE_AUTH_KEY=tskey-auth-XXXX TAILSCALE_HOSTNAME=pyhome-rpi /usr/local/bin/tailscale_autoconfig.sh

7) Bezpieczeństwo:
   - Nie commituj kluczy do repozytorium.
   - Ustaw uprawnienia 600 dla pliku z kluczem.
   - Po zakończeniu usuwaj klucz (skrypt to robi automatycznie, jeśli klucz był w `/etc/tailscale/authkey`).
   - Revokuj auth key z panelu Tailscale po użyciu jeśli był jednorazowy.

8) Debug:
   - Sprawdź status: `tailscale status`
   - Sprawdź ip: `tailscale ip -4`
   - Logi systemd: `journalctl -u tailscale-autoconfig.service -b` 
