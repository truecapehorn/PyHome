# PyHome

PyHome to lokalny system Smart Home złożony z dwóch aplikacji:

- `server/` - serwer Flask pełniący rolę panelu administracyjnego i warstwy konfiguracji systemu Smart Home.
- `client/` - osobna aplikacja operatorska z dashboardem do sterowania domem, uruchamiana niezależnie od serwera.

Projekt został przygotowany na bazie założeń z `SMART_HOME_GUIDE.md` oraz rzeczywistych danych domu i urządzeń z `devices.md`.

## Funkcje MVP

- model danych: dom, pokoje, urządzenia, sceny, harmonogramy, logi, ustawienia;
- seed danych dla domu `Traugutta` i urządzeń BleBox z pliku `devices.md`;
- panel konfiguracji serwera pod `/` z formularzami dla domu, pomieszczeń, urządzeń, scen i harmonogramów;
- REST API do pobierania stanu, sterowania urządzeniami i aktywacji scen dla klienta;
- Socket.IO do aktualizacji zmian stanu w czasie zbliżonym do rzeczywistego;
- prosty silnik harmonogramów uruchamiany po stronie serwera;
- osobny dashboard klienta z widokiem pomieszczeń, scen, harmonogramów i historii zdarzeń.

## Uruchomienie serwera

1. Utwórz i aktywuj środowisko Python 3.11+.
2. Zainstaluj zależności:

```bash
pip install -r server/requirements.txt
```

3. Uruchom serwer:

```bash
python server/run.py
```

Domyślnie serwer uruchamia się pod adresem `http://127.0.0.1:5000` i pokazuje panel konfiguracji systemu pod trasą główną `/`.

## Uruchomienie klienta

Klient jest osobną aplikacją operatorską, podobnie jak kiosk w CyberTap. Uruchom go niezależnie:

```bash
python client/run.py
```

Domyślnie klient działa pod adresem `http://127.0.0.1:5001` i łączy się z serwerem pod `http://127.0.0.1:5000/api`.

## Start całego systemu (Windows)

Na wzór CyberTap możesz uruchomić cały system jednym skryptem:

```powershell
.\start_system.ps1
```

Skrypt:

- tworzy lub naprawia `.venv`;
- instaluje zależności z `server/requirements.txt`;
- uruchamia serwer na porcie `5000`;
- czeka na gotowość serwera;
- uruchamia klienta na porcie `5001`.

## Konfiguracja

- Konfiguracja serwera znajduje się w `server/.env.example`.
- Klient może korzystać ze statycznego `client/src/config.js` albo z dynamicznej konfiguracji generowanej przez `client/run.py`.
- Domyślny tryb integracji z urządzeniami to `mock`, dzięki czemu UI i logika działają bez fizycznego sprzętu.
- Aby próbować wysyłać komendy do BleBox, ustaw `PYHOME_DEVICE_BRIDGE_MODE=live`.

### Obsługa klucza API (API Key)

W nowszej wersji dodano obsługę klucza API służącego do zabezpieczenia komunikacji między klientem a serwerem.

- Gdzie generować i zarządzać kluczem:
	- Na serwerze w panelu administracyjnym (`/admin/config`) dostępna jest sekcja **Klucz API (komunikacja klient–serwer)** z przyciskami `Generuj bezpieczny klucz` i `Kopiuj`.
	- Generowanie klucza wywołuje endpoint `POST /admin/config/generate-api-key`, który tworzy nowy, bezpieczny klucz, zapisuje go w tabeli konfiguracyjnej w bazie i ustawia w konfiguracji aplikacji (`app.config["API_KEY"]`).

- Jak klient obsługuje klucz:
	- Klient ma teraz modal `Klucz API` (przycisk w górnym pasku "Połączenie"), w którym można wkleić klucz wygenerowany w panelu administracyjnym.
	- Po zapisaniu klucz jest przechowywany lokalnie w przeglądarce: najpierw w sesji aplikacji, a jeśli sesja nie istnieje — w `localStorage` pod kluczem `pyhome_api_key`.
	- Klucz jest następnie dołączany do żądań wysyłanych z klienta w nagłówku `X-API-Key` (konwencja komunikacji klient→serwer).

- Działanie po stronie serwera:
	- Przy starcie aplikacji serwer próbuje załadować klucz API z tabeli `Config` i ustawić go w `app.config["API_KEY"]` (jeśli istnieje).
	- Po wygenerowaniu nowego klucza w panelu administracyjnym wartość jest zapisywana w bazie i od razu aktywowana w konfiguracji aplikacji — nie jest wymagany restart procesu w typowym scenariuszu (aktualizacja `app.config` następuje po wygenerowaniu).

- Bezpieczeństwo i uwagi praktyczne:
	- Klucz API to tajny sekret — nie umieszczaj go w repozytorium. Plik `server/.env` i panel admina to oddzielne miejsca; generowanie w panelu zapisuje klucz do bazy (bezpośrednio dostępny dla serwera).
	- Klient przechowuje klucz lokalnie (w przeglądarce). Jeśli urządzenie z klientem jest współdzielone, rozważ użycie oddzielnych mechanizmów bezpieczeństwa lub wyczyszczenie klucza po użyciu.
	- Minimalna długość akceptowanego klucza po stronie serwera to 8 znaków; server generuje 64-znakowy klucz (bezpieczny hex).

- Szybkie kroki (przykład):
	1. Wejdź do panelu admina: `/admin/config` → sekcja Klucz API.
	2. Kliknij `Generuj bezpieczny klucz` → skopiuj wartość.
	3. W kliencie kliknij górny pasek `Połączenie` → wklej klucz w modal `Klucz API` → `Zapisz klucz`.
	4. Klient będzie wysyłać klucz w nagłówku `X-API-Key` przy kolejnych żądaniach.

 - Konfiguracja serwera znajduje się w [server/.env.example](server/.env.example). Aby nadpisać ustawienia środowiskowe, utwórz plik `server/.env` (w katalogu `server/`) i ustaw tam zmienne, np.:

```bash
cat > server/.env <<'EOF'
PYHOME_SECRET_KEY=change-me
PYHOME_API_KEY=pyhome-local-key
PYHOME_HOST=0.0.0.0
PYHOME_PORT=5000
PYHOME_DEVICE_BRIDGE_MODE=live
EOF
```

- Domyślny tryb integracji z urządzeniami to `mock` — działa bez fizycznego sprzętu i jest bezpieczny do rozwoju UI oraz backendu.
- Aby włączyć komunikację z rzeczywistymi urządzeniami, ustaw `PYHOME_DEVICE_BRIDGE_MODE=live` w `server/.env` i zrestartuj serwer, np.:

```bash
# Jeśli uruchamiasz serwer ręcznie w venv:
python server/run.py

# Lub, jeśli korzystasz z systemd (RPi):
sudo systemctl restart pyhome.service
```

- Uwaga: zmiany w `server/.env` są wczytywane przy starcie serwera — wymagana jest ponowna inicjalizacja procesu.
- Dla pełnej obsługi WebSocket (niższe opóźnienia i lepsze zachowanie Socket.IO) zaleca się zainstalowanie `eventlet` w środowisku serwera:

```bash
pip install eventlet
```

## Podział ról aplikacji

- `Server` - konfiguracja domu, urządzeń, scen i harmonogramów; baza danych; API; harmonogramy; integracje sprzętowe.
- `Client` - codzienna obsługa domu z poziomu tabletu lub panelu ściennego: sterowanie światłami, scenami i odczyt stanu.

## Ważne ograniczenie

Tryb `live` korzysta z warstwy HTTP przygotowanej pod lokalną integrację BleBox, ale konkretne ścieżki API mogą wymagać dopasowania do Twojej wersji firmware i modeli urządzeń. W trybie `mock` cała logika działa lokalnie na bazie danych i jest bezpieczna do rozwoju UI oraz backendu.

## Uruchamianie i zatrzymywanie PyHome na LINUX (krótka instrukcja)

Po zmianach skrypty `start_pyhome.sh` i `stop_pyhome.sh` uruchamiają i zamykają serwer oraz klienta jako procesy działające w tle. Kilka przydatnych poleceń:

- Uruchom system:

```
bash start_pyhome.sh
```

- Sprawdź PID-y zapisane podczas uruchamiania:

```
cat .pyhome.pids
```

- Zatrzymaj system (zalecane):

```
bash stop_pyhome.sh
```

- Jeśli chcesz zatrzymać ręcznie (awaryjnie):

```
# Zakończ procesy zapisane w .pyhome.pids (najpierw SIGTERM, potem SIGKILL jeśli potrzeba)
kill $(cat .pyhome.pids) || true
sleep 2
kill -9 $(cat .pyhome.pids) 2>/dev/null || true
```

- Sprawdź czy porty nasłuchują (np. serwer na 5000):

```
ss -ltnp | grep 5000 || sudo netstat -ltnp | grep 5000
```

Uwaga: `stop_pyhome.sh` próbuje najpierw wysłać łagodne zakończenie (SIGTERM), a jeśli proces nie odpowie, wymusi zabicie (SIGKILL). Jeżeli masz dodatkowe menedżery procesów (systemd, supervisor), rozważ użycie ich do stabilnego uruchamiania usług.

## Autostart Projektu na RPI

Stworzyłem usługę systemd (pyhome.service), która przy każdym starcie Raspberry Pi uruchamia serwer i klienta Twojego projektu PyHome.

Możesz teraz zarządzać projektem za pomocą standardowych poleceń:

- `sudo systemctl status pyhome` – aby sprawdzić czy działa.
- `sudo systemctl stop pyhome` – aby zatrzymać.
- `sudo systemctl start pyhome` – aby uruchomić ponownie.

Aplikacja jest dostępna pod adresami:

- Panel admina: [http://192.168.1.101:5000](http://192.168.1.101:5000)
- Klient: [http://192.168.1.101:5001](http://192.168.1.101:5001)


## Dostęp zdalny (spoza sieci domowej)

PyHome działa lokalnie, ale można uzyskać do niego dostęp z telefonu komórkowego lub innego urządzenia poza siecią domową — bez przekierowania portów i bez stałego IP.

### Opcja 1: Tailscale VPN (zalecana)

[Tailscale](https://tailscale.com) to darmowy VPN mesh oparty na WireGuard. Tworzy prywatną sieć między urządzeniami bez żadnej konfiguracji routera.

**Instalacja na Raspberry Pi / Linux:**

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

Terminal wyświetli link autoryzacyjny — otwórz go w przeglądarce i zaloguj się na konto Tailscale.  
Na urządzeniu bez monitora (headless):

```bash
sudo tailscale up --qr        # wyświetla kod QR do zeskanowania telefonem
# lub z kluczem auth (bez interakcji):
sudo tailscale up --authkey=tskey-auth-XXXXXXXXXXXXXXX
```

**Sprawdź adres Tailscale RPi:**

```bash
tailscale ip -4           # np. 100.64.12.34
tailscale status          # lista podłączonych urządzeń
```

**Autostart po restarcie:**

```bash
sudo systemctl enable --now tailscaled
```

**Instalacja na telefonie:** Pobierz aplikację Tailscale (Android / iOS) i zaloguj się na to samo konto.

Po połączeniu wejdź w przeglądarce telefonu na `http://100.64.12.34:5001` — to panel klienta PyHome.

---

#### Ograniczenia Tailscale

Kilka praktycznych rzeczy, o których warto pamiętać przy używaniu Tailscale:

- Wymaga internetu do autoryzacji i zarządzania (control plane). Po autoryzacji urządzenia mogą łączyć się P2P, ale logowanie i panel zarządzania działają przez serwery Tailscale.
- Darmowy plan ma limity (liczba urządzeń, brak zaawansowanych ACL/SSO); funkcje enterprise są płatne.
- Jeśli bezpośrednie P2P nie jest możliwe (symetryczny NAT), ruch może iść przez relay (DERP) — większe opóźnienia i przesył przez serwery Tailscale.
- Subnet routing i exit node wymagają dodatkowej konfiguracji i mogą wystawić część sieci lokalnej — używaj ostrożnie reguł firewall.
- Tailscale nie wystawia publicznych, certyfikowanych URL (jeśli potrzebujesz publicznego HTTPS → użyj Cloudflare Tunnel lub reverse proxy + Let's Encrypt).
- Niektóre protokoły multicast/rozgłoszeniowe lub specyficzne usługi sieciowe mogą nie działać bez dodatkowej konfiguracji.


### Konfiguracja `client/src/config.js`

Plik `config.js` automatycznie wybiera właściwy adres serwera w zależności od tego, skąd otwarto stronę:

```js
const _LOCAL_HOST     = "192.168.1.101";   // adres RPi w sieci lokalnej
const _TAILSCALE_HOST = "100.64.12.34";    // adres Tailscale RPi — zmień na swój!
```

- Otwarcie z sieci lokalnej (`192.168.1.101:5001`) → używa lokalnego IP
- Otwarcie przez Tailscale (`100.x.x.x:5001`) → używa adresu Tailscale
- Inny host → fallback na port 5000 aktualnego hosta

Adres Tailscale RPi sprawdzisz poleceniem `tailscale ip -4` na RPi.

---

### Opcja 2: Cloudflare Tunnel (bezpłatny, bez konta Tailscale)

Generuje publiczny URL bez przekierowania portów:

```bash
# Jednorazowy tunel (tymczasowy URL):
cloudflared tunnel --url http://localhost:5000
```

Dla stałego URL z własną domeną: skonfiguruj tunnel w panelu Cloudflare.

---

### Opcja 3: Przekierowanie portów na routerze

Najmniej bezpieczna opcja — wystawia Flask bezpośrednio na internet.  
**Wymagania minimum:** HTTPS (certyfikat Let's Encrypt) + silny klucz API w `.env`.

1. Przekieruj port 5000 i 5001 na IP RPi w ustawieniach routera.
2. Skorzystaj z DynDNS (np. DuckDNS) jeśli nie masz stałego IP.

---

## Aplikacja mobilna Android (MobileApp)

Folder `MobileApp/` zawiera natywną aplikację Android opartą na [Capacitor](https://capacitorjs.com/) — ten sam dashboard klienta (`www/`) opakowany w webview i zainstalowany jako APK na telefonie lub tablecie.

### Konfiguracja połączenia

Przy pierwszym uruchomieniu pojawia się modal **⚙ Ustawienia połączenia**. Wpisz adres serwera PyHome, np.:

```
http://192.168.1.100:5000
```

lub adres Tailscale, jeśli łączysz się spoza sieci lokalnej:

```
http://100.x.x.x:5000
```

Następnie zaloguj się nazwą użytkownika i hasłem (tak samo jak w przeglądarce). Adres jest zapisywany lokalnie na urządzeniu — przy kolejnych uruchomieniach nie trzeba go wpisywać ponownie.

### Przebudowanie APK (generowanie nowego pliku instalacyjnego)

Po każdej zmianie kodu w `MobileApp/www/` lub `AndroidManifest.xml` należy przebudować APK:

**Krok 1 — ustaw JAVA_HOME** (jednorazowo; jeśli nie ustawiony na stałe):

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
```

**Krok 2 — synchronizacja plików www → Android i build:**

```powershell
cd C:\Users\truec\python_scripts\PyHome\MobileApp
npx cap sync android
cd android
.\gradlew.bat assembleDebug
```

**Krok 3 — gotowy APK:**

```
MobileApp\android\app\build\outputs\apk\debug\app-debug.apk
```

Skopiuj plik na tablet (USB / pendrive) i zainstaluj ręcznie, albo użyj `adb`:

```powershell
adb install app\build\outputs\apk\debug\app-debug.apk
```

### Debug vs Release — czym się różni?

| | `assembleDebug` (debug) | `assembleRelease` (release) |
|---|---|---|
| Przeznaczenie | Testowanie i instalacja własna | Dystrybucja / Google Play |
| Podpisywanie | Automatyczny klucz testowy Android SDK | Własny keystore — musisz wygenerować |
| Optymalizacja | Brak (wolniejsza, większy plik) | Pełna (minifikacja, ProGuard) |
| Instalacja `adb install` | Tak | Tak (po podpisaniu) |
| Instalacja poza Play | Tak — wystarczy włączyć „Nieznane źródła" | Tak — wymaga podpisanego APK własnym kluczem |
| Logi `adb logcat` | Pełne | Ograniczone |

**`assembleDebug` jest wystarczające do użytku domowego** — różnica w wydajności jest minimalna, a instalacja jest prostsza. Release jest potrzebny tylko jeśli chcesz publikować aplikację w sklepie.

### Wymagania środowiskowe

- **Android Studio** zainstalowane (dostarcza JDK oraz Android SDK)
- **Node.js** (dla `npx cap sync`)
- Zmienna `ANDROID_HOME` powinna wskazywać na SDK: `C:\Users\<user>\AppData\Local\Android\Sdk`

---

## Ostatnie usprawnienia
- **[Server+Client] Zdarzenia domowe z załącznikami plików:** Dodano moduł ręcznie wprowadzanych zdarzeń domowych (serwis, zakup, awaria itp.). Nowe modele `HomeEvent` i `HomeEventAttachment` w bazie danych. API REST: pełny CRUD zdarzeń (`GET/POST/PUT/DELETE /api/events`), upload plików (`POST /api/events/<id>/attachments`), pobieranie i usuwanie załączników (`GET/DELETE /api/attachments/<id>`). Na kliencie nowy przycisk nawigacyjny „📋 Zdarzenia domowe" otwiera modal z listą zdarzeń; edytor umożliwia dodawanie/edycję opisu, kategorii, daty oraz zarządzanie załącznikami (obrazy, PDF, DOC, XLSX i inne — do 50 MB).

- **[Repo] Dodano plik preferencji agenta:** Dodano `AGENT_PREFERENCES.md` zawierający zasady commitowania i dokumentacji.

- **[Server] Logowanie komunikacji z MiBox:** dodano plik `logs/mibox.log` z rotacją (5 MB); wszystkie komendy ADB (keyeventy, głośność, status) są logowane przez `comm_logger`.
- **[Server+Client] Monitorowanie stanu On/Off MiBox:** dodany poller w tle (co 10 s) odpytuje urządzenia MI Box o stan zasilania i pushuje zmiany do klienta przez WebSocket (`mibox:update`).
- **[Client] Pole FM Tuner na smartfonie:** pole częstotliwości radiowej na małych ekranach (≤520 px) wyświetla się teraz poniżej selektora wejścia zamiast poza ekranem.
- **[Client] Przyciski preset FM w aplecie Yamaha:** przycisk 📻 ładuje zaprogramowane presety z amplitunera przez API i wyświetla je jako przyciski do szybkiego przestrajania.
- **[Client] Poprawka wyglądu modalu Logowanie:** naprawiono efekt Chrome autofill (żółte tło), dodano `overflow-y: auto` i `padding` na overlaycie; spójny styl inputów z resztą aplikacji.
- **[Server+Client] Backup pełnej bazy danych (JSON):** serwer udostępnia endpoint `GET /backup/export` pobierający JSON z całą bazą (schema_version 1 — encje: Config, Settings, Users, Rooms, Devices, Yamaha, Sceny, Harmonogramy, Grupy, Automatyzacje). Import przez `POST /backup/import` czyści bazę i wgrywa nową konfigurację. Panel dostępny w panelu admina pod `/backup`.
- **[Server+Client] System automatyzacji warunkowych:** dodano model `Automation` z sześcioma typami wyzwalaczy — `device_on`, `device_off`, `temp_above`, `temp_below`, `meter_above`, `meter_below`. Każda automatyzacja ma konfigurowalny cooldown, opcjonalne opóźnienie startu i zatrzymania (sekundy) oraz flagę aktywności. Zarządzanie (CRUD) dostępne bezpośrednio z dashboardu klienta przez REST API (`/api/automations`).
- **[Client] Zapis wartości do Modbus Holding Register:** przy czujnikach analogowych (`analog_sensor`) z zapisywalnym rejestrem Holding Register dostępny jest przycisk ✏️ otwierający inline-edytor wartości — umożliwia ustawienie dowolnej wartości rejestru z poziomu panelu operatora.

- **[Client+Server] Sterowanie Xiaomi MI Box S (Android TV) + strona Media:** Dodano obsługę odtwarzacza multimedialnego Xiaomi MI Box S przez ADB over WiFi (`adb-shell`). Nowy serwis `mibox.py` umożliwia włączanie/wyłączanie (KEYCODE_WAKEUP/SLEEP) i sterowanie głośnością (przyciski +/−). Na serwerze strona "Amplituner" przemianowana na "Media" — zawiera teraz sekcję odtwarzaczy Android TV (CRUD: dodaj/edytuj/usuń). Na kliencie przycisk nawigacyjny "Amplituner" → "Media"; panel modalny wyświetla sterowanie Yamaha oraz MI Box z przyciskami Wł/Standby i regulacją głośności. Nowy model `MiBox` w bazie, nowe API endpoints `/api/mibox/devices`.

- **[Server] Harmonogram: jasność dimmerów + obsługa Yamaha:** W panelu admina formularze tworzenia i edycji harmonogramu zyskały suwak jasności (1–100%) dla urządzeń dimmer (tryb smooth) oraz sekcję konfiguracji amplitunerów Yamaha (zasilanie, wejście, głośność, częstotliwość tunera).
- **[Server] Domyślne sortowanie tabel po ID:** Wszystkie tabele w panelu admina (użytkownicy, pokoje, harmonogramy, sceny, grupy, Yamaha, automatyzacje) domyślnie sortowane są rosnąco po ID. Kolumny akcji oznaczone jako `no-sort`.
- **[Server] Amplituner: pole Dom zastąpione Pomieszczeniem:** Model `YamahaAmp` posiada teraz pole `room_id` (FK do tabeli `room`). Formularze dodawania i edycji amplitunerów wymagają Pomieszczenia zamiast Domu.

- **[Client+Server] Filtrowanie danych dashboardu per dom:** Po zmianie domu na kliencie sceny, grupy, automatyzacje, harmonogramy i logi filtrowane są wyłącznie do urządzeń należących do wybranego domu. W panelu admina formularz urządzenia (nowy/edycja) zawiera dropdown "Dom", który filtruje listę pokoi do wybranego domu.

- **[Server] Filtr domu we wszystkich formularzach panelu admina:** Formularze harmonogramów, scen, grup, automatyzacji i amplitunerów Yamaha zawierają teraz dropdown „Dom", który filtruje listę pokoi/urządzeń. Tabela urządzeń wyświetla kolumnę „Dom". Model YamahaAmp zyskał pole `home_id` z automatyczną migracją SQLite.

- **[Client+Server] Obsługa wielu użytkowników i domów oraz logowanie:** Dodano logowanie po stronie serwera i klienta, szyfrowane hasła (bcrypt), panel zarządzania użytkownikami z rolami i granularnymi uprawnieniami, możliwość zmiany hasła oraz wybór domu w kliencie z filtrowaniem widoku po wybranym domu; poprawiono też wyświetlanie czasu ostatniej synchronizacji w lokalnej strefie czasowej.

- **[Server] Poprawka: urządzenie "wyłączone" w UI mimo fizycznego działania:** Naprawiono cztery powiązane problemy — Tuya i Yeelight teraz weryfikują stan urządzenia po wysłaniu komendy (readback 0,5 s); poller wykrywa fałszywy odczyt stanu `off` przez podwójne sprawdzenie zanim zaktualizuje bazę; harmonogram auto-off obsługuje teraz wszystkie wyjątki sprzętowe zamiast tylko `ValueError/TypeError`.

- **[Client+Server] Timer auto-wyłączenia urządzenia:** Kliknięcie na nazwę urządzenia na dashboardzie otwiera modal z ustawieniami timera — pole na minuty do auto-wyłączenia (0 = brak limitu) oraz przełącznik aktywności akcji. Serwer (nowy endpoint `PATCH /api/device/<id>/timer`) zapisuje ustawienia w polu `meta` urządzenia, śledzi czas włączenia (`auto_off_turned_on`) i cyklicznie (co 30 s) wyłącza urządzenia po przekroczeniu limitu.
- **[Client] Większy suwak głośności amplitunera:** Suwak głośności w panelu Yamaha jest teraz wyższy i lepiej dostoswany do obsługi dotykowej. Wartość wyświetlana jest w dB zamiast procentów (0% = −80 dB, 80% ≈ −3 dB). Suwaki głośności w modalu scen i harmonogramów również wyświetlają wartości w dB.
- **[Server] Konfiguracja max głośności Amplituner w dB:** Pole „Max głośność Amplituner" na stronie konfiguracji serwera przyjmuje teraz wartości w dB (np. −3 dB) zamiast procentów. Wewnętrzne przeliczanie dB ↔ % odbywa się transparentnie.

- **[Client+Server] Wyświetlanie pogody:** serwer cyklicznie (co 30 min) pobiera aktualną pogodę i 5-dniową prognozę z Open-Meteo API (bezpłatne, bez klucza) na podstawie adresu domu geokodowanego przez Nominatim. Widget pogody (ikona, temperatura, opis, wiatr, wilgotność) wyświetlany jest w nagłówku dashboardu klienta. Kliknięcie otwiera modal z kartą "Dziś" i siatką 5-dniowej prognozy. Dane pushowane przez Socket.IO (`weather:update`); endpoint `GET /api/weather` udostępnia cache serwera.
- **[Server] Nastawianie częstotliwości FM przez YNCA TCP (port 50000) dla Yamaha RX-V671:** Yamaha RX-V671 nie obsługuje HTTP XML dla tunera (400 Bad Request). Nowy serwis YNCA przez TCP port 50000 (`@TUN:BAND=FM`, `@TUN:FMFREQ={val}`) umożliwia poprawne nastawianie i odczyt częstotliwości radiowej z dokładnością do 0,1 MHz.

- **[Client+Server] Sterowanie amplitunerem Yamaha RX-V671:** dodano pełną integrację — dedykowany serwis HTTP/XML (`yamaha.py`), panel sterowania w osobnym oknie modalnym (on/off, wybór wejścia HDMI/AV/Tuner/…, suwak głośności), możliwość włączenia/wyłączenia i ustawienia wejścia przez harmonogramy oraz sceny. Nowe modele bazy danych: `YamahaAmp`, `ScheduleYamahaAction`, `SceneYamahaAction`; admin panel z CRUD amplitunerów.
- **[Server+Client] Usunięcie Tuya z formularza urządzenia:** Protokół Tuya usunięty z listy dostępnych protokołów w formularzu tworzenia/edycji urządzenia.
- **[Server+Client] Sterowanie grupowe urządzeń:** Dodano model DeviceGroup z pełnym CRUD — grupy on/off jako bistabilny przycisk na dole dashboardu klienta z sygnalizacją stanu, modal edytora na kliencie, osobna strona zarządzania grupami na serwerze (/groups) z możliwością dodawania, edycji i usuwania grup.
- **[Server] Eksport i import urządzeń do/z Excel:** panel admina (/admin/devices) zawiera teraz przyciski "Eksportuj Excel" i "Importuj Excel". Eksport pobiera plik `.xlsx` z pełną listą urządzeń (14 kolumn). Import dopasowuje urządzenia po nazwie i pomieszczeniu — tworzy nowe lub aktualizuje istniejące; wynik importu (utworzone/zaktualizowane/pominięte) pokazywany jest na stronie.
- **[Server] Obsługa urządzeń Tuya Smart (protokół lokalny):** dodano nowy serwis `tuya.py` (tuya) oraz integrację w `device_service.py`. Protokół `tuya` jest teraz dostępny przy tworzeniu/edycji urządzeń, a w liście modeli pojawiły się: Tuya Smart Switch, Dimmer, RGB, Plug i Sensor.

- **[Client] Sceny przeniesione nad sekcję Pomieszczeń:** panel Scen wyświetlany jest teraz jako pełna pozioma siatka bezpośrednio pod przyciskami Harmonogramów i Ostatnich zdarzeń. Układ jest w pełni responsywny na laptopie i tablecie.
- **[Client+Server] Pełne zarządzanie Scenami i Harmonogramami z poziomu klienta:** Sceny i Harmonogramy można teraz dodawać, edytować i usuwać bezpośrednio z pulpitu klienta — formularze otwierają się w modalach z spójnym ciemnym interfejsem. Serwer udostępnia nowe endpointy REST: `POST/PUT/DELETE /api/scenes`, `POST/PUT/DELETE /api/schedules`.
- **[Client] Harmonogramy i Ostatnie zdarzenia przeniesione do osobnych okien modalnych:** Główna strona klienta ma teraz przyciski szybkiej nawigacji otwierające modalne okna dla Harmonogramów (z CRUD) i Ostatnich zdarzeń.
- **[Client] Wykres temperatury z wyborem zakresu czasowego:** Kliknięcie na przycisk 📈 przy czujniku temperatury otwiera okno modalne z wykresem (Chart.js) i wyborem zakresu: 1 godz., 24 godz., 7 dni, 30 dni.

- **[Client] Monostabilny bez tekstu na przycisku:** z przycisku monostabilnego usunięto widoczne etykiety `Wyłącz` i `Włączony`, pozostawiając wyłącznie sygnalizację stanem podświetlenia.
- **[Client] Chwilowe podświetlenie scen i lepszy feedback monostabilny:** przyciski scen nie pokazują już etykiet `Uruchom`/`Uruchomione` i podświetlają się tylko na moment kliknięcia. Dla przycisku monostabilnego poprawiono wizualne przytrzymanie: podczas trzymania jest podświetlony i pokazuje stan `Włączony`.
- **[Client] Aktywny stan scen i stabilniejsze długie przytrzymanie monostabilne:** przyciski scen podświetlają się, gdy scena jest aktywna, a etykieta zmienia się na `Uruchomione`. Poprawiono też obsługę monostabilnego przycisku tak, aby długie przytrzymanie nie było zrywane przez odświeżenie UI.
- **[Client] Monostabilny przycisk i sceny ze spójnym wyglądem:** w trybie monostabilnym etykieta przycisku pokazuje teraz `Wyłącz` lub `Włączony`, a podświetlenie zależy od faktycznego stanu urządzenia. Przyciski scen zostały wystylizowane tak, aby wyglądały jak przyciski sterowania urządzeniami.
- **[Client+Server] Live-sync stanów ON/OFF urządzeń:** dashboard cyklicznie wywołuje synchronizację live, a backend odczytuje bieżące stany urządzeń z integracji sprzętowych i aktualizuje tylko te, które faktycznie się zmieniły (np. po zmianie z innej aplikacji lub przyciskiem ściennym). Dodatkowo klient nie nakłada równoległych odpytań, ma krótki cooldown po ręcznym kliknięciu i wstrzymuje polling podczas aktywnego sterowania (np. przeciąganie dimmera), żeby zachować płynność.
- **[Client+Server] Yeelight z osobnym serwisem i suwakiem gestów:** obsługa `Yeelight LED Bulb 1S` została wydzielona do osobnego serwisu backendu, niezależnego od integracji BleBox. Dashboard klienta ma teraz szeroki dimmer gestów: kliknięcie przełącza `ON/OFF`, a przesuwanie palcem lub myszką płynnie ustawia jasność.
- **[Server] Rozdzielenie adresowania BleBox i Modbus w formularzach urządzeń:** dla `rest_http` dostępne jest pole `Kanał (BleBox)`, a dla `Modbus TCP` osobne pole `Adres rejestru (Modbus)` wraz z wyborem obszaru rejestrów. Eliminuje to konflikt między numerem kanału BleBox i adresem rejestru Modbus.
- **[Client+Server] Pojedynczy przycisk sterowania urządzeniem:** dashboard klienta zastępuje zestaw `Przełącz`/`ON`/`OFF` jednym podświetlanym przyciskiem. W konfiguracji urządzenia można teraz wybrać tryb bistabilny lub monostabilny, a klient obsługuje oba warianty zgodnie z ich charakterem pracy.
- **[Server] Logowanie temperatury do bazy danych:** serwer zapisuje odczyty temperatury z czujników do bazy danych, umożliwiając późniejszą analizę i wizualizację historii.
- **[Server] Rozszerzenie pola Typ urządzenia:** dodano nowe typy urządzeń oraz usprawniono obsługę istniejących, co pozwala na lepszą integrację i konfigurację sprzętu.
- **[Client+Server] Sceny w trybie best-effort:** uruchamianie scen nie przerywa się już na pierwszym niedostępnym urządzeniu. Serwer wykonuje wszystkie możliwe akcje i zwraca raport częściowych błędów, a klient pokazuje komunikat „uruchomiona częściowo” z listą problematycznych urządzeń.
- **[Client] Komunikaty błędów i sukcesu dla scen:** dashboard wyświetla teraz czytelny komunikat po uruchomieniu sceny oraz przy błędzie API, zamiast pozostawiania informacji wyłącznie w konsoli przeglądarki.
- **[Server] Stabilizacja aktywacji scen w API:** endpoint `POST /api/scenes/<id>/activate` zwraca teraz kontrolowany błąd JSON (`502`) zamiast nieobsłużonego `500`, gdy wystąpi problem wykonania sceny (np. błąd urządzenia w trybie `live`).
- **[Server] Sceny dostępne w harmonogramach:** na formularzach dodawania i edycji `Schedule` dodano listę wyboru skonfigurowanych scen. Powiązane sceny są uruchamiane automatycznie przy starcie harmonogramu.
- **[Client+Server] Sceny z przyciskiem chwilowym i stanem docelowym:** przywrócono konfigurację stanu docelowego (`Włącz`/`Wyłącz`) per urządzenie na formularzach `Scene`. Dashboard klienta uruchamia scenę pojedynczym przyciskiem `Uruchom` (akcja chwilowa), co umożliwia sceny typu „Wyjście z domu”.
- **[Server] Spójność harmonogramu z wybranym pomieszczeniem:** na formularzach `Schedule` lista urządzeń jest automatycznie filtrowana po polu `Pomieszczenie` (z opcją `Globalny` bez filtrowania). Dodano też walidację backendu, która blokuje zapis harmonogramu z urządzeniami spoza wskazanego pokoju.
- **[Server] Licznik urządzeń widocznych w formularzu harmonogramu:** na stronach dodawania i edycji `Schedule` wyświetlany jest licznik `Widoczne urządzenia`, który aktualizuje się dynamicznie po zmianie filtra `Pomieszczenie`.
- **[Server+Client] Konfigurowalny interwał odświeżania czujników temperatury:** na stronie edycji i dodawania urządzenia dodano pole `Interwał odświeżania czujnika (sekundy)`. Dashboard klienta korzysta z tej wartości i automatycznie odświeża każdy czujnik temperatury zgodnie z jego ustawieniem.
- **[Server] Sortowanie danych w tabelach panelu konfiguracji:** dodano klikalne nagłówki kolumn na stronach tabel (`Users`, `Home`, `Room`, `Devices`, `Schedule`, `Scene`) z przełączaniem kolejności rosnąco/malejąco. Kolumny akcji zostały wyłączone z sortowania, a ostatnie ustawienie sortowania jest zapamiętywane po odświeżeniu strony.
- **[Client+Server] Uproszczenie widoku edycji sceny:** strona edycji sceny ma uproszczony układ: nazwa na górze i lista urządzeń poniżej.
- **[Client+Server] Aktywacja scen z dashboardu:** scena uruchamiana jest pojedynczym przyciskiem chwilowym i wykonuje zapisane stany docelowe urządzeń.
- **[Server] Usuwanie rekordów i poprawiona edycja powiązań urządzeń:** dodano akcje „Usuń” w tabelach `Home`, `Room`, `Devices`, `Schedule` i `Scene`. Formularze `Scene` i `Schedule` (dodawanie i edycja) korzystają teraz z listy checkboxów urządzeń, co pozwala łatwo zmieniać powiązania bez używania `Ctrl`.
- **[Server] Edycja zapisanych rekordów Home i Room:** dodano osobne strony edycji dla istniejących wpisów `Home` oraz `Room` wraz z akcją „Edytuj” bezpośrednio w tabelach. Umożliwia to zmianę nazw, adresu domu, typu pomieszczenia i przypisania pomieszczenia do domu.
- **[Server] Edycja zapisanych scen i harmonogramów:** dodano osobne strony edycji dla istniejących rekordów `Scene` i `Schedule` wraz z możliwością zmiany przypisanych urządzeń oraz parametrów czasu/aktywności. Tabele `Scene` i `Schedule` zawierają teraz akcję „Edytuj”.
- **[Server] Rozdzielenie panelu konfiguracji na osobne strony tabel:** dodano niezależne podstrony `Users`, `Home`, `Room`, `Devices`, `Schedule` i `Scene`, każdą w układzie tabelarycznym. Dla `Room`, `Devices`, `Schedule` i `Scene` dodano osobne strony „dodaj nowy”, połączone linkami z odpowiednich tabel.
- **[Client+Server] Skrypt startowy Windows (`start_system.ps1`):** dodano uruchamianie całego systemu jednym poleceniem na wzór CyberTap. Skrypt przygotowuje `.venv`, instaluje zależności, uruchamia serwer, czeka na gotowość i następnie startuje klienta.

- **[Server] Usunięcie obsługi wielu domów (model Home):** Uproszczono architekturę systemu — usunięto model `Home` i wszystkie powiązane kolumny `home_id` z modeli `Room`, `User`, `Schedule`, `YamahaAmp`. Jeden serwer obsługuje teraz jedną lokalizację bezpośrednio przez obiekty `Room → Device`. Usunięto filtry „Dom" z formularzy, tabel i dashboardu klienta; panel nawigacji, backup i scheduler zostały zaktualizowane.
- **[Server] Oddzielne interwały i cooldowny dla mierników i czujników temperatury:** Scheduler używa teraz osobnych konfigurowalnych interwałów — `sensor_log_interval` dla `temperature_sensor` i `meter_log_interval` (domyślnie 30 s) dla `analog_sensor`. Analogicznie cooldown automatyzacji jest wybierany per typ wyzwalacza: `automation_temp_cooldown` dla `temp_above/below` i `automation_meter_cooldown` (domyślnie 30 s) dla `meter_above/below`. Wszystkie cztery wartości są dostępne i opisane na stronie konfiguracji w panelu admina.
- **[Client] Wykres historii pomiarów dla mierników analogowych:** Przy każdym mierniku analogowym (typ: analog_sensor) dostępny jest teraz przycisk 📈 otwierający wykres historii z wyborem zakresu 1h/24h/7d/30d (analogicznie jak dla czujników temperatury). Wykres wyświetla właściwą jednostkę miernika (np. W, kWh, A) pobraną z danych — zamiast hardcoded °C. Wartości mierników są zapisywane cyklicznie do tabeli Temperature w bazie danych.



*Ostatnia aktualizacja: 31 sierpnia 2026*
