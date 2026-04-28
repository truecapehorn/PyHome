# Przewodnik: Inteligentny Dom na Szynie DIN (Python + Modbus/REST)

Ten dokument opisuje kompleksową architekturę systemu Smart Home opartego na przewodowych oraz bezprzewodowych modułach we/wy, standardzie Modbus TCP oraz czujnikach temperatury, zintegrowanych z autorską aplikacją we Flasku.
# Przewodnik: Inteligentny Dom na Szynie DIN (Python + Modbus/REST)

Ten dokument opisuje kompleksową architekturę systemu Smart Home opartego na przewodowych oraz bezprzewodowych modułach we/wy, standardzie Modbus TCP oraz czujnikach temperatury, zintegrowanych z autorską aplikacją we Flasku.

---

## 1. Szczegółowe Porównanie Sprzętu (Hardware Comparison)

### Moduły w wersji rozproszonej.
* **BleBox**: Działa w sieci WiFi 2.4GHz i posiada własne API. W Twojej bazie danych Device będzie obsługiwany przez protokół rest_http. Idealnie wpisuje się w strategię Fetch API dla akcji typu „włącz światło”

* **Zamel Supla**: Podobnie jak BleBox, opiera się na WiFi, ale jest systemem o charakterze open-source. Komunikacja z Twoim Flaskiem może odbywać się przez MQTT (który Twój system również przewiduje) lub przez Cloud API.Supla oferuje bardzo szeroki wachlarz urządzeń na szynę DIN, co zbliża ją do rekomendowanych w źródłach rozwiązań takich jak Kincony.



### Moduły centralne do rozdzielnicy (szyna DIN) pod kątem Modbus TCP i czujników DS18B20.

* **Sterownik FATEK PLC FBs-60MCJ2-AC**
* **Kincony KC868-A16**
* **Waveshare Modbus POE Relay**
* **Shelly Pro 4PM**



Porównanie modułów centralnych:

| Cecha | **Kincony KC868-A16** (Rekomendowany) | **Waveshare Modbus POE Relay** | **Shelly Pro 4PM**|
| :--- | :--- | :--- | :--- |
| **Ilość Przekaźników** | **16** (10A / 250V AC) | **8** (10A / 250V AC) | **4** (16A, max 40A łącznie) |
| **Wejścia Cyfrowe** | **16** (Optoizolowane) | **8** (Optoizolowane) | **4** (Przystosowane do 230V)|
| **Obsługa DS18B20** | **TAK** (Dedykowane piny) | **NIE** (Wymaga konwertera RS485) | **TAK** (Przez moduł "Add-on") |
| **Protokoły** | Modbus TCP, MQTT, HTTP, TCP | Modbus TCP, HTTP, MQTT | REST API, MQTT, Modbus |
| **Zasilanie** | 12V DC | **PoE** lub 7-36V DC | 110-240V AC |
| **Pomiar Energii** | Nie (wymaga zewn. licznika) | Nie | **TAK** (Na każdym kanale) |
| **Cena/Możliwości** | Najlepszy stosunek cena/ilość I/O | Kompaktowy, zasilanie kablem LAN | Najwyższy standard, ekran LCD |

### Analiza Modułów:
1. **Sterownik FATEK PLC FBs-60MCJ2-AC**. Klasyczny sterownik PLC o największej liczbie wejść i wyjść w zestawieniu. Jest to system modułowy, który można rozbudowywać o dodatkowe rozszerzenia, jednak obsługa czujników temperatury DS18B20 wymaga w tym przypadku zewnętrznych konwerterów komunikujących się przez Modbus RTU
2.  **Kincony KC868-A16:** To urządzenie jest "kombajnem". Płacisz raz i masz wszystko: wejścia, wyjścia i obsługę temperatury. Idealne jako serce systemu.
3.  **Waveshare Modbus POE:** Świetne do mniejszych rozdzielni, gdzie masz tylko skrętkę (PoE). Bardzo solidne wykonanie przemysłowe.
4.  **Shelly Pro 4PM:** Wybierz do obwodów krytycznych (lodówka, piec), gdzie chcesz znać zużycie prądu.
5. **BleBox** jest droższy, ale oferuje łatwiejszą, bezpośrednią integrację lokalną z Twoim Flaskiem przez HTTP API. 
6. **Zamel Supla** jest rozwiązaniem tańszym i bardziej społecznościowym, ale w Twojej architekturze może wymagać dodatkowej warstwy komunikacji (np. brokera MQTT).

---

## 2. Szacunkowe Koszty (Budget Estimates)

Orientacyjne ceny rynkowe za jednostkę (stan na 2024/2025):
* 	**Fatek PLC:** -  brak cen
*   **Kincony KC868-A16:** ok. **450 – 650 zł** (Kompleksowe rozwiązanie na 16 kanałów).
*   **Waveshare Modbus POE (8ch):** ok. **180 – 250 zł** (Tanie, ale wymaga dodatków dla temperatury).
*   **Shelly Pro 4PM:** ok. **350 – 420 zł** (Wysoki standard, pomiar mocy).
*   **Czujnik DS18B20 (z kablem):** ok. **8 – 15 zł** (Tanie i niezawodne).
*   **Licznik energii Modbus (np. SDM630):** ok. **350 – 500 zł** (Monitoring całego domu).

---

## 3. Funkcje

* **Centralny serwer domowy** z danymi:
  * Zarządzanie użytkownikami, tworzenie kont użytkowników.
	* Dane domu.
  * Nazwy pomieszczeń.
	* Nazwy i adresy komunikacji urządzeń,  przypisanie ich do pomieszczeń.
  * Zarządzanie urządzeniami, ich przypisaniem do pomieszczeń. Jak mają się wyświetlać na aplikacji klienckiej.
	* Przechowywanie danych z harmonogramów.
	* Logowanie zdarzeń jak alarmy, powiadomienia, stany urządzeń, wskazania czujników.


* **Aplikacja kliencka** komunikująca się z serwerem. Ma ona za zadanie wyświetlanie i sterowanie:
	* Wizualizacja (CSS Grid)
	* Sterowanie oświetleniem.
	* Sterowanie grzejnikowymi siłownikami termoelektrycznymi.
	* Odbieranie danych z czujników temperatury.
	* Sterowanie bramami garażowymi.
	* Sterowanie urządzeniami według harmonogramu, zarządzanie harmonogramem.
  * Wyświetlanie, zarządzanie i sterowanie OZE i HVAC, CO, CWU.
  * Wyświetlanie danych z mierników energii.
	* Wyświetlanie CCTV.


### Dodatkowe właściwości
  
* **Dostęp zdalny** aby zapewnić sterowanie domem poza zasięgiem domowej sieci Wi‑Fi (najlepiej działający bez zewnętrznego IP). Ale wszystkie dane muszą się znajdować na serwerze domowym.
* Działanie przycisków z podtrzymaniem (**bistabilne**) z podświetleniem.
* Działanie przycisków bez podtrzymania (**monostabilne**).
* Komunikacja z urządzeniami poprzez protokoły **http rest**, **Modbus TCP**, **MQTT**.

---

## 4. Architektura Serwera (Flask & REST API)

Serwer pełni rolę "Mózgu" systemu. Zarządza komunikacją ze sprzętem i udostępnia dane dla aplikacji klienckiej. 

### A. Struktura Bazy Danych (SQLAlchemy / SQLite)
Proponowany schemat relacyjny zapewniający elastyczność:

1. **User**: `id`, `username`, `password_hash`, `role` (admin/user). admin ma prawa do konfiguracji wszystkiego, user moze tylko sterować z poziomu aplikacji klienckiej.

2. **Home**: `id`, `name` (np. "Dom pod Lasem"), `address`.

3.  **Room**: `id`, `home_id` (FK), `name` (np. "Salon"), `type` (kitchen, bedroom, etc.).

4.  **Device**: 
    *   `id`, `room_id` (FK), `name` (np. "Światło Główne").
    *   `type` (relay, sensor, dimmer).
    *   `protocol` (modbus_tcp, rest_http).
    *   `ip_address`, `port`.
    *   `address_index` (np. numer cewki Modbus lub ID czujnika).
    *   `last_state` (ostatni znany stan).
	*	`priority` (1-10, gdzie 1 to najwyższy priorytet – np. lodówka, a 10 najniższy – np. ozdobne oświetlenie ogrodu).

5. **Schedule**: (Definicja czasu i dni pracy):
	*  `id`, `room_id` (FK), name (np. "Oświetlenie zewnętrzne", "Tryb Nocny").
	*	`week_day` (dni tygodnia: np. 1-5 dla dni roboczych, 6-7 dla weekendów).
	*	`start_time` (godzina i minuta rozpoczęcia).
	*	`stop_time` (godzina i minuta zakończenia).
	* (Uwaga: tutaj usuwamy pole device_id, ponieważ przenosimy je do tabeli niżej)

6. **ScheduleDevices**: (Tabela łącząca urządzenia z harmonogramami (relacja wiele-do-wielu z `Device`)):
	*	`id` klucz główny.
	*	`schedule_id` (FK): powiązanie z konkretnym harmonogramem z tabeli Schedule.
	*	`device_id` (FK): powiązanie z konkretnym urządzeniem z tabeli Device.
	* Zastosowanie: Ta tabela pozwala na przypisanie wielu urządzeń (np. 5 różnych lamp) do jednego wspólnego harmonogramu czasowego

7. **Scene** (Definicja nastrojów/akcji):
	*	`id`,`name` (np. "Kino", "Sen", "Powrót").

8. **SceneDevices** (Powiązanie urządzeń ze scenami):
	*`id`, `scene_id` (FK), `device_id` (FK), `target_state` (wartość, jaką urządzenie ma przyjąć w tej scenie).

9. **DeviceLog**: `id`, `device_id` (FK), `value`, `timestamp` 	(historia zmian stanów urządzeń i odczytów z czujników temperatury)
10. **Settings**: `APIKEY` (Klucz po który bedzie uwierzytelniał komunikacje miedzy klientem a serwerem)

#### Przykład wdrożenia tabeli pośredniczącej ScheduleDevices w kodzie SQLAlchemy

	from flask_sqlalchemy import SQLAlchemy

	db = SQLAlchemy()

	# 1. Tabela pośrednicząca ScheduleDevices [1]
	class ScheduleDevices(db.Model):
    	__tablename__ = 'schedule_devices'
    	id = db.Column(db.Integer, primary_key=True)  # Klucz główny [1]
    	schedule_id = db.Column(db.Integer, db.ForeignKey('schedule.id'), nullable=False)
    	device_id = db.Column(db.Integer, db.ForeignKey('device.id'), nullable=False)

	# 2. Tabela Schedule (Harmonogram) [1]
	class Schedule(db.Model):
    	__tablename__ = 'schedule'
		id = db.Column(db.Integer, primary_key=True)
		room_id = db.Column(db.Integer, db.ForeignKey('room.id'))
		name = db.Column(db.String(100))           # np. "Oświetlenie zewnętrzne"
		week_day = db.Column(db.String(20))        # np. "1-5" (dni robocze)
		start_time = db.Column(db.String(5))       # format h:m
		stop_time = db.Column(db.String(5))        # format h:m

		# Definicja relacji wiele-do-wielu przez tabelę pośredniczącą
		devices = db.relationship('Device', secondary='schedule_devices', backref='schedules')

	# 3. Tabela Device (Urządzenie) [1]
	class Device(db.Model):
		__tablename__ = 'device'
		id = db.Column(db.Integer, primary_key=True)
		room_id = db.Column(db.Integer, db.ForeignKey('room.id'))
		name = db.Column(db.String(100))
		type = db.Column(db.String(50))            # relay, sensor, dimmer
		protocol = db.Column(db.String(50))        # modbus_tcp, rest_http
		ip_address = db.Column(db.String(15))
		port = db.Column(db.Integer)
		address_index = db.Column(db.Integer)
		last_state = db.Column(db.String(50))
		priority = db.Column(db.Integer)           # Priorytet 1-10 [1]

**Kluczowe aspekty tej implementacji:**
* **Relacja Wiele-do-Wielu**: Dzięki zastosowaniu parametru `secondary='schedule_devices'` w definicji relacji, SQLAlchemy automatycznie zarządza wpisami w tabeli pośredniczącej podczas dodawania urządzeń do harmonogramu.
* **Klucze obce (FK)**: Tabela `ScheduleDevices` łączy `schedule_id` z `device_id`, co pozwala „Mózgowi” systemu (serwerowi Flask) na szybką identyfikację wszystkich odbiorników, które muszą zostać wysterowane w danym oknie czasowym.
* **Priorytety**: Tabela `Device` zawiera pole `priority`, co w połączeniu z harmonogramem może służyć do inteligentnego zarządzania energią (np. wyłączanie urządzeń o niskim priorytecie w nocy lub przy braku słońca).


#### Przykład  tabeli SceneDevices w kodzie SQLAlchemy.

	from flask_sqlalchemy import SQLAlchemy

	db = SQLAlchemy()

	# 1. Tabela Scene (Definicja nastroju/akcji)
	class Scene(db.Model):
		__tablename__ = 'scene'
		id = db.Column(db.Integer, primary_key=True)
		name = db.Column(db.String(100), nullable=False)  # np. "Kino", "Sen", "Powrót"

		# Relacja do tabeli łączącej urządzenia ze sceną
		devices = db.relationship('SceneDevices', backref='scene', cascade="all, delete-orphan")

	# 2. Tabela SceneDevices (Tabela łącząca z dodatkowym polem stanu)
	class SceneDevices(db.Model):
		__tablename__ = 'scene_devices'
		id = db.Column(db.Integer, primary_key=True)
		scene_id = db.Column(db.Integer, db.ForeignKey('scene.id'), nullable=False)
		device_id = db.Column(db.Integer, db.ForeignKey('device.id'), nullable=False)

		# Kluczowe pole: stan, który urządzenie ma przyjąć po aktywacji sceny
		target_state = db.Column(db.String(50), nullable=False)  # np. "off", "on", "20%", "22.5"

	# 3. Tabela Device (zgodnie z Twoją specyfikacją) [1]
	class Device(db.Model):
		__tablename__ = 'device'
		id = db.Column(db.Integer, primary_key=True)
		name = db.Column(db.String(100), nullable=False)
		protocol = db.Column(db.String(50))   # modbus_tcp, rest_http [1]
		last_state = db.Column(db.String(50))  # ostatni znany stan [1]
		priority = db.Column(db.Integer)      # priorytet energii (1-10)

**Dlaczego ta struktura jest istotna dla systemu?**
* Złożone scenariusze: Pozwala to na realizację profesjonalnych funkcji, takich jak scena „Wieczór filmowy”, która jednocześnie przyciemnia oświetlenie, opuszcza rolety i ustawia odpowiedni klimat.

* Integracja różnych standardów: Ponieważ w tabeli `Device` przechowujesz informacje o protokołach (Modbus TCP, REST API), jedna scena może jednocześnie wysłać komendę do modułu Kincony (przewodowo) i do modułu BleBox (przez WiFi).

* Lokalne przetwarzanie: Cała ta logika jest wykonywana przez Twój centralny serwer domowy, co zapewnia, że sceny działają nawet bez dostępu do internetu, a Twoje preferencje nie opuszczają budynku.

Dzięki tak zaprojektowanej tabeli `SceneDevices`, Twoja aplikacja kliencka może w bardzo prosty sposób aktywować złożone automatyzacje, przesyłając do serwera Flask jedynie identyfikator sceny. Serwer następnie odczyta wszystkie powiązane urządzenia i ich stany docelowe, wykonując fizyczne akcje na sprzęcie.

### B. REST API - Komunikacja Serwer <-> Klient
Aplikacja kliencka (Tablet/WWW) komunikuje się z Flaskiem przez JSON:

*   `GET /api/rooms` - Pobiera listę pomieszczeń i urządzeń.
*   `GET /api/device/<id>` - Pobiera aktualny stan konkretnego urządzenia.
*   `POST /api/device/<id>/control` - Wysyła komendę (np. `{"action": "toggle"}` lub `{"set_temp": 22}`).
*   `GET /api/sensors/history` - Pobiera dane do wykresów temperatury.

---

## 5. Technologie Komunikacji: Fetch API vs WebSockets

Aby interfejs na tablecie (Kiosk) był płynny i nowoczesny, używamy dwóch uzupełniających się technologii.

### A. Porównanie „Życiowe”

| Cecha | **Fetch API** (List / SMS) | **WebSockets** (Rozmowa telefoniczna) |
| :--- | :--- | :--- |
| **Kto zaczyna?** | Zawsze Klient (Tablet). | Dowolna strona (Serwer lub Klient). |
| **Opóźnienia** | Małe (wymaga każdorazowego nawiązania połączenia). | Minimalne (połączenie jest cały czas otwarte). |
| **Efektywność** | Średnia (przesyłanie nagłówków przy każdym zapytaniu). | Bardzo wysoka (minimalna ilość danych w strumieniu). |
| **Zastosowanie** | Jednorazowe akcje: „Włącz światło”. | Dane na żywo: „Wykres temperatury / Alerty”. |

### B. Kluczowe Różnice Techniczne
1.  **Model Komunikacji:**
    *   **Fetch API (HTTP):** To model **zapytanie-odpowiedź**. Klient (tablet) wysyła zapytanie, serwer (Flask) odpowiada i połączenie zostaje zamknięte. Jeśli chcesz wiedzieć, czy temperatura się zmieniła, tablet musi zapytać ponownie (tzw. *polling*).
    *   **WebSockets:** To połączenie **dwukierunkowe i ciągłe**. Raz nawiązujesz połączenie i obie strony mogą „mówić” do siebie w dowolnym momencie.

2.  **Dlaczego potrzebujemy obu?**
    *   **Fetch API** jest idealny do sterowania. Klikasz „Włącz światło” -> wysyłasz Fetch -> dostajesz potwierdzenie OK. Jest prosty i niezawodny.
    *   **WebSockets** są niezbędne do monitoringu. Gdy temperatura w rozdzielnicy wzrośnie (awaria), serwer Flask natychmiast "wpycha" (push) alert na tablet, bez czekania aż tablet sam zapyta.

### C. Strategia Hybrydowa (Jak to połączyć w kodzie?)
1.  Używaj **Fetch API** do wszystkich akcji typu "zrób coś teraz" (np. kliknięcie przycisku).
2.  Używaj **WebSockets** (przez bibliotekę `Flask-SocketIO`), aby serwer informował tablet o zmianach stanu, które zaszły w tle (np. odczyt temperatury co 1 minutę lub zmiana stanu wejścia cyfrowego).

---

## 6. Aplikacja Kliencka (Dashboard Kiosk)

Interfejs zaprojektowany specjalnie pod tablet zamontowany na ścianie (tryb Kiosk).

### Technologie:
*   **Frontend:** HTML5, CSS3 (z wykorzystaniem **CSS Grid** dla responsywny układu kaflowego).
*   **Interakcja:** JavaScript (Hybryda: **Fetch API** do akcji + **Socket.IO** do nasłuchu zmian).
*   **Jinja2:** Serwer Flask dynamicznie generuje szkielet strony na podstawie bazy danych.

### Cechy Interfejsu Kiosk:
*   **Ciemny motyw (Dark Mode):** Mniejsze zmęczenie oczu i oszczędność energii.
*   **Duże kafle (Touch Friendly):** Przyciski łatwe do trafienia palcem.
*   **Podgląd Statusu:** Na ekranie głównym widoczne są najważniejsze informacje: średnia temperatura, ilość zapalonych świateł, status bramy.

---

## 7. Technologia: Modbus TCP w Praktyce

Modbus TCP to protokół, w którym odwołujesz się do konkretnych "rejestrów" (adresów pamięci) w urządzeniu.

### Przykładowa Mapa Rejestrów:
*   `Coil 0-15`: Przekaźniki (0 = Wyłączony, 1 = Włączony).
*   `Input Register 0-X`: Wartości z czujników DS18B20.

**Kod Python (Przykład odczytu temperatury):**
```python
from pyModbusTCP.client import ModbusClient

client = ModbusClient(host="192.168.1.100", port=502)
if client.open():
    # Odczyt rejestru 0 (np. temperatura z pierwszego DS18B20)
    raw_temp = client.read_holding_registers(0, 1)[0]
    real_temp = raw_temp / 10.0
    print(f"Temperatura: {real_temp}°C")
```

---

## 8. Zaawansowane Koncepcje i Sugestie

Gdy już opanujesz podstawy, Twój system może obsługiwać znacznie więcej:

### A. Monitoring Bezpieczeństwa Rozdzielnicy
*   **Styki pomocnicze bezpieczników:** Podłącz styki sygnałowe z ograniczników przepięć lub wyłączników nadprądowych do wejść cyfrowych modułu. Python wyśle Ci powiadomienie, gdy „wywali” prąd.

### B. Inteligentne Scenariusze (Logic Engine)
*   **Przycisk "Master Switch":** Jeden fizyczny przycisk przy drzwiach, który uruchamia funkcję `power_off_all()` w Twoim Flasku.
*   **CWU (Ciepła Woda Użytkowa):** Sterowanie pompą cyrkulacyjną na podstawie harmonogramu.

### C. Integracja z OZE i HVAC
*   **Pompa Ciepła / Rekuperacja:** Sterowanie przez Modbus RTU/TCP.
*   **Monitoring Fotowoltaiki:** Odczyt danych z falownika PV przez Modbus TCP, aby optymalizować zużycie energii.

---
*Opracowano dla projektu PyHome - v2.0 (Wersja Kompletna)*

# TODO:

- [x] Dostosowanie aplikacji pod kątem dodanie obsługi urządzeń przez Modbus TCP. (Coils (00001-09999), Discrete Inputs (10001-19999), Input Registers (30001-39999), Holding Registers (40001-49999).)

  1. Coils (Cewki / Wyjścia binarne)
     - Typ danych: 1-bitowy (0 lub 1).
     - Dostęp: Odczyt i Zapis (R/W).
     - Zastosowanie: Sterowanie wyjściami cyfrowymi, np. włączanie/- wyłączanie przekaźnika, silnika czy lampki.
     - Adresowanie: Zazwyczaj zakres 00001–09999. 

  2. Discrete Inputs (Wejścia dyskretne)

     - Typ danych: 1-bitowy (0 lub 1).
     - Dostęp: Tylko Odczyt (RO).
     - Zastosowanie: Monitorowanie stanu wejść cyfrowych, np. czujników krańcowych, przycisków lub stanów alarmowych.
     - Adresowanie: Zazwyczaj zakres 10001–19999. 

  3. Input Registers (Rejestry wejściowe)
     - Typ danych: 16-bitowy (liczba całkowita).
     - Dostęp: Tylko Odczyt (RO).
     - Zastosowanie: Przechowywanie danych pomiarowych z zewnątrz, np. aktualna temperatura, ciśnienie czy natężenie prądu odczytane z przetwornika analogowego.
     - Adresowanie: Zazwyczaj zakres 30001–39999. 

  4. Holding Registers (Rejestry przechowywania)
     - Typ danych: 16-bitowy (liczba całkowita).
     - Dostęp: Odczyt i Zapis (R/W).
     - Zastosowanie: Najbardziej uniwersalne rejestry. Służą do przechowywania parametrów konfiguracyjnych, nastaw (setpointów) oraz danych roboczych, które użytkownik może zmieniać.
     - Adresowanie: Zazwyczaj zakres 40001–49999

- [x] Trzeba też pole wyboru "Protokół" na stronie edycji urządzeń zrobić wybieralne
  - (rest_http, Modbus TCP). 
-- [x] Tak samo trzeba zmienić na wybieralne pole wyboru "Model kontrolera".  
  - (Fatek PLC, wLightBox, wLightBoxS, dimmerBox, switchBox, switchBoxD, switchBox Light, shutterBox, shutterBoxDC, gateBox, gateBoxPro, doorBox, airSensor, tempSensor, humiditySensor, rainSensor, windSensor, proximitySensor, openSensor, inputSensor, inBox, actionBox, uRemote, sRemote, µWiFi.).

-- [x] Przenieść pola w edycji urządzenia. Ma być w tej kolejności:
  - dla Modbus TCP: Nazwa, Pomieszczenie, Tryb Przycisku, Model kontrolera, Nazwa Kontrolera, Protokół, Ip, Port, Obszar Modbus, Adres Rejestru (Modbus), Priorytet.
  - A dla rest_http: Nazwa, Pomieszczenie, Tryb Przycisku, Model kontrolera, Nazwa Kontrolera, Protokół, Ip, Port, Kanał, Priorytet.

- [x] Zmienić pole Pomieszczenie w urządzeniach na pole, w którym można samemu wpisać wartość. (Zrealizowano: pole jest teraz edytowalne, użytkownik może wpisać dowolną nazwę pomieszczenia)
- [x] Dodać możliwość sterowania żarówka Yeelight LED Bulb 1S (192.168.1.210 port:55443). Jest to biała żarówka typu dimmer. Dodać do pola wybieralnego Model Kontrolera.
- [ ] Zrobić nowy program ze stroną http. Program bedzie prostym symulatorem Modbus Slave Simulator (Serwer) do testowania PyHome.
-- [x] Po stronie klienta.
  - Przenieść harmonogramy do innego okna.
  - Przenieść Ostatnie zdarzenia do innego okna.
  - Dodać odnośniki na głównej stronie.
  - Zrobić tak, aby harmonogramy były edytowalne z poziomu klienta: dodawanie, edycja, kasowanie. UI takie same jak na kliencie.
  - Zrobić, aby sceny też można było edytować, kasować i dodawać; UI takie same jak na kliencie.
  - Zrobić tak, że gdy kliknę pole czujnika temperatury, otworzy się okno z wykresem temperatury; umożliwić wybór zakresu czasowego wykresu.
- [x] Na kliencie. Przenieść sceny na górę pod linki gdzie są harmonogramy i zdarzenia.
- [x] Zrobic funkcjonalność taką aby mozna było wyeksportowac do pliku xml wszystkie urządzenia. I aby można było z pliku xml ładowac konfiguracje tych urządzeń. Wtedy bym mógł w excelu np skonfigurowac urządzenia i załadowac wszystko do serwera. Jeszcze lepiej aby to działało na plikach excel.
- [ ] Dodac obsługę urządzeń Tuya. Dodac nowy plik w services do ich obsługi i obsługę urządzeń w tabeli Devices.

  - Tuya Smart Inc.:,192.168.1.211
  - Tuya Smart Inc.:,192.168.1.84
  - Tuya Smart Inc.:,192.168.1.69
    - Tuya Device ID — ID urządzenia z aplikacji Tuya / Smart Life
    - Tuya Local Key — klucz lokalny z portalu Tuya IoT Platform
    - Wersja protokołu Tuya — 3.1 / 3.3 / 3.4 / 3.5 (domyślnie 3.3)
    - Pole DPS Index (wcześniej "Kanał BleBox") pokazuje się dla Tuya i zmienia etykietę na DPS Index (Tuya) — dla switcha wpisz 1
    Jak zdobyć Device ID i Local Key: Wejdź na iot.tuya.com → Cloud → swój projekt → urządzenia — tam znajdziesz Device ID i Local Key dla każdego urządzenia.

  - [ ] Tuya jest jeszcze w olu wyboru urządzeń. Wywalić 
  - [x] Dodać sterowanie grupowe. Czyli sterowanie grupą urządzeń on/off 
    - Przycisk na kliencie jak w scenach tylko ze bistabilny z sygnalizacją on/off.
    - Pozycja na samym dole ekranu klienta
    - Możliwość dodawania i edycji i usunięcia scen grupowych z poziomu serwera i klienta.
    - Osobne okno na serwerze do zarządzania tymi scenami.
  
- [x] Odświeżanie stanow urządzeń na kliencie nie działa jak należy. Nie wiem czy to nie problem ze nie działa WebSockets?
- [x] Dodac sterowanie amplitunerem yamaha rx-v671 192.168.1.102 (api jest).Sterowanie on/off, sterowanie głośnością (suwak), wybór wejścia (hdmi1,,..., tuner, v-aux,...).
  - Aplet sterowania w oddzielnym oknie w stylu okna harmonogramów 
  - Możliwość załączenia i wyłączenia za pomocą harmonogramu (wybór jakie wejście ma użyć przy uruchomieniu, nastawa głośność). Dodanie nowego pliku py do services.
  - Możliwość uruchamiania amplitunera za pomocą scen (wybór wejścia, nastawa głośność).
  - Dodaj możliwość nastawienia głośność przy starcie dla harmonogramu.
  - Dodaj możliwość wyboru czestotliwości radiowej jeżeli wejście jest ustawione na tuner.
  - Jak ustawiłem w harmonogramie godzine startu i godzine stopu i włacz przy starcie. To Yamaha sie uruchomiła ale nie wyłączyła sie o godzinie stopu.
  - W konfiguracji sceny dla yamaha przy wyborze wejscia na tuner dodaj możliwość nastawienia częstotliwości radiowej.
  - Dla ustawionej sceny dla Yamaha  na przycisku pokazuje 0 urządzen 
  - Zmień limit głośność do obecnych 80%
  - W aplecie Yamaha zmien kolor dla stanu On z Zielonego na taki sam jak w przyciskach bistabilnych.
  - Nie odświeża głośność, stanu uruchomienia, wejscia jeżeli zmieniłem je za pomocą pilota.
  
  - Nie nastawia częstotliwości radiowej na wybraną wartość i dla scen i dla harmonogramu.
  - Nie ma wyboru częstotliwości radiowej przy wyborze wejścia na tuner  na stronie amplitunera. Amplituner musi sie wtedy też przestraiać na inną częstotliwość jak wybiore inną.
  
  - [x] Nadal wszędzie amplituner nie przestraja się na wybraną częstotliwość radiową.
  - [x] Nadal nie monitoruje na bieżąco parametrów amplitunera. Użytkownik może zmienić np. głośność za pomoca pilota a program nadal wisi na starej wartości.
  - W konfiguracji na stronie serwera dodaj przełącznik toggle z opisem Amplituner Yamaha. Jak jest OFF to nie wyświetlaj wszystkich informacji na stronie klienta odnośnie amplitunera. Czyli dodatkowego linka, mozliwosci dodawania scen, harmonogramu itp. . Jak jest ON to wyswietlaj wszystkie możliwości.
  
- [x] Dodać na stronie wyświetlanie aktualnej i prognozowanej na 5 dni do przodu pogody.(Oczywiescie dla adresu domu jaki jest ustawiony w bazie danych )
  - Na stronie klienta wyświetlanie aktualnej pogody u góry ekranu, a po kliknięciu na nią otwiera się okno z prognozą.
  - Oczywiście serwer ma ją monitorowac nie klient . Klient ma tylko ją wyświetlac. 
  
- [x] Dodac sterowanie zmierzchowe do harmonogramów. 
  - Chciałbym włączać i wyłączać urządzenia w zależności od wschodu i zachodu słońca.
  - Czyli chcę np. o zachodzie słońca włączyć jakieś lampy i o zachodzie wyłączyć.
  - Trzeba dodać jeszcze w minutach przesunięcie +/-, włączenia i wyłączenia tych urządzeń.
  
- [ ] Na serwerze na stronie "Edytuj Device" i "Dodaj nowe urządzenie". Wartosci pola wyboru "Model kontrolera" przesunąc na pole "Nazwa kontrolera" (usunąc urządzenia marki Tuya). A model kontrolera ma być też polem wyboru ale z wartosciami: Fatek PLC, BleBox, Yeelight. 
- [ ] Na stronie konfiguracji na serwerze dodac dodatkowe przełaczniki toggle odnośnie urządzeń jakie są używane w domu. Dotyczy to urządzeń wpisanych do pola wyboru "Model kontrolera" czyli urządzeń Fatek PLC, BleBox, Yeelight.
  - Jeżeli są na off to nie chce aby były wyswietlane informacje o tych urządzeniach na kliencie i na serwerze w "Edytuj Device" i "Dodaj nowe urządzenie". 
  - Przełacznik toggle od Yamahy ma ukrywać też odnośnik Amplituner na stronie serwera.
  - 
- [x] Błąd na Raspberry Pi podczas importowania Excela: "Błąd: Nie można wczytać pliku Excel: 'SpooledTemporaryFile' object has no attribute 'seekable'". Spowodowane tym, że nie pobieram pliku z przeglądarki otwartej na RPi.
- [x] Na kliencie : 
  - Przenieść informacje o ilości pomieszczeń, urządzeń i aktywnych świateł pod adres domu u góry z prawej; usuń pole "Średnia temperatura".
- [x] Dodac funkcjonalność Akcji w panelu scen. Chcę np. że gdy uruchomię wyjście A, uruchomi się wyjście B. Lub gdy temperatura na czujniku spadnie/wzrośnie, uruchomi się określone urządzenie. Logika powinna być na serwerze i przechowywana w bazie danych; frontend na kliencie. Podobnie jak w aplikacji BleBox, zachowując kolorystykę strony klienta.
- [x] Trzeba zrobić dla każdego urządzenia osobne okno w kliencie, które otwiera się po kliknięciu nazwy urządzenia. W tym oknie ma być pole do wpisywania wartości w minutach, po których urządzenie ma się wyłączyć, oraz pole do zaznaczenia, czy akcja jest aktywna.
- [x] Potrzebuje wiekszego (wyższego) suwaka głośność w amplitunerze. 
- [x]  Chciałbym aby ten suwak był wyskalowany w dB. Teraz 0% = -80dB, 10% = -70dB 50% = -32dB, 80% = -3dB, Patrz jeszcze ustawienie Max głośność Yamaha w konfiguracji na stronie serwera, tez trzeba zadawac w dB. (Możesz zmienic ta nazwe na Max głośność Amplituner)
- [x]  Dodać możliwość zadania jasności dla lamp z tą możliwością (dimmer), przy tworzeniu harmonogramu, scen i akcji.
- [x]  Dla serwera:
  - [x]  Dla protokou modbus ustaw domyślnie port 502
  domyślne sortowanie tabeli device po ID. I jak zmienię to sortowanie, to jak odświeżę stronę, aby pamiętało ostatnie sortowanie.
  - [x]  Dla urządzeń takich jak czujniki temperatury dać możliwość skalowania czytanej wartości. Jeśli odczyt zwraca 1234, na dashboardzie można wyświetlić 1.234, 123.4 lub 12.34. Dodać nowy typ odpowiedni do czytania nie tylko czujników temperatury, ale np. wartości z mierników energii, parametrów fotowoltaiki i innych wartości liczbowych. Dodać też skalowanie odczytanych lub zadanych wartości oraz możliwość wczytywania wartości do urządzeń z poziomu dashboardu.
- [x]  Na serwerze:
    - [x]  Dodac na stronie Device tabela dodatkowa kolumne do zaznaczanie czy dane urządzenie jest uruchomione czy też nie. Dawało by to możliwosc blokady odczytu i sterowania na wypadek serwisu.
    - [x]  Dodaj wszystkie pola dla urządzeń w eksporcie i imporcie plików Excela. Teraz jest tam taka kolumna meta i capabilities, które posiadają ważne ustawienia, a nie można ich łatwo edytować z poziomu Excela.- [x] Na serwerze dodać możliwość eksportu i importu backupu wszystkich danych dotyczących danego domu: adresy, amplitunery, urządzenia, konfiguracja, sceny, akcje, grupy, harmonogramy, pomieszczenia itd. Na wypadek reorganizacji bazy danych system powinien informować o błędach w imporcie i, jeśli to możliwe, pomijać problemy. Miałem problem na RPi, bo struktura bazy danych się zmieniła po `git pull` i program nie wystartował; dopiero po usunięciu bazy danych serwer i klient uruchomiły się ponownie.

- [ ] Zrobienie wersji instalacyjnej projektu. Tak aby nie ujawniać na innych komputerach kodu projektu.

- [x] Na kliencie wyświetlanie czasu lokalnego dla "Ostatnia synchronizacja"
- [x] Na kliencie i serwerze. 
  - [x] Dodanie obsługi wielu użytkowników z poziomu serwera. 
  - [x] Poziomy użytkowników:
    - [x]  admin prawo do wchodzenia na wszystkie okna i zmian. Dodawanie użytkowników, nadawanie praw użytkowników do wejścia i zmian:
      - [x]  do panelu konfiguracji na serwerze. Jeśli nie ma, to tylko wejście na klienta.
      - [x]  do wszystkich zmian (dotyczy harmonogramów, scen, grup,akcji,auto-wyłączania itp.)
  - [x] Panel logowania na serwerze i kliencie. 
  - [x] Hasło szyfrowane
  - [x] Możliwość przypomnienia hasła emailem.
  - [x] możliwość zmiany hasła.
  
- [x] Przy tworzeniu i edycji użytkownika user (tylko admin), potrzeba zaznaczac jakie prawa ma ten użytkownik w domu.

- [x] Na serwerze dodac taką samą funkcjonalność tworzenia harmonogramu jaka jest w kliencie. Możliwość edycji jasności dla żarówek dimmmer i mozliwosc uruchomienia amplitunera.
- [x] Na serwerze zrobic  domyślne sortowanie po ID we wszystkich tabelach. I zrobic poprawne sortowanie  rosnące i malejące dla kazdej kolumny we wszystkich tabelach.
- [x] Dasz rade sterowac urządzeniem takim jak Odtwarzacz multimedialny 4K XIAOMI MI Box S (192.168.1.97). Chodzi mi sterowanie typy wł/wył, zwiększanie i zmniejszanie głośność.?
  - [x]  Jezeli tak to dodaj dodawanie jego  na strone serwera  na strone Amplitunera.
  - [x]  A na kliencie wyświetlaj pod sterowaniem amplitunera.
  - [x]  I zmień nazwe tych stron z Amplituner na "Media".
- [x]  Poprawic wyswietlanie pól na stronie dodania i edycji harmonogramu. Chodzi o wyświetlanie na ekranie laptopa. Chce aby Wyzwalacz Start byl po lewej a Wyzwalacz Stop był po prawej. Oczywiscie nie dotyczy to wyswietlania na ekranie smartfona , gdzie pola musza być jedna pod drugą.
- [x]  POprawic wygląd szerokich tabel na ekranie telefonu komórkowego. Tabele wychodzi poza pole przeznaczone na tabele. Trzeba rozszerzyć te pole.
- [x]  Dodac dla harmonogramów wyzwalanie jednorazowe (bez godziny stopu). Np włącz o jakiejś godzinie lub wyłącz.
- [x]  Możesz przystosowac panel akcji (automatyzacji) do tego aby działał też nie tylko na stany urządzen i temperatury, ale także na stany wartości z mierników.? Dla przykłądu jezli miernik zmierzy moc większą lub mniejsza od zadanej to ma właczyć lub wyłączyć urządzenie. Zmiana i na serwerze i na kliencie.  
- [x]  Zmien wysokość slaidera lampy typu dimmer. Chciałbym aby ten pasek miał  wysokokośc podobna do włacznika bistabilnego. Zaznacz w komentarzu gdzie tą wysokość zmieniać.  
- [x] Zmienic wygląd strony serwera na dark mode.
- [x] Tabele na stronach serwera na moim lenovo tab 11 (tablet) wystaja poza pole przeznaczone dla nich. Prosze o rozszerzenie pola.
- [x] Dodac stopke na dole strony serwera z informacją o dacie ostatniej zmiany w kodzie programu.
- [x] Przerobić stronę klienta tak:
  - [x] Przenieść pole Harmonogramy na dół nad Grupy urządzeń. Nie jako oddzielną stone, ale aby upodobnic ją do panelu Grupy urządzeń i Akcje (automatyzacje)
  - [x] Rozdzielić panel "Pomieszczenia i urządzenia" na oddzielne strony dosępne jako zakładki o nazwach pomieszczeń. Plus odzilna zakładka "Wszystkie pomieszczenia".
  - [x] Przenieść informacje widoczne na górnym panelu (Połączenie,WebSocket,Ostatnia synchronizacja, user ) blizej prawego końca panela.
- [x] Dodać wpisywanie api-key (klucz do komunikacji miedzy klientem a serwerem);
    - [x] Na cliencie po kliknieciu na napis Połączenie w górnym pnaelu.
    - [x] Na serwerze w panelu Konfiguracja systemu. Możliwość Generowanie bezpiecznego klucza w tym panelu.
- [x] Dodanie pliku log dla komunikacji z MiBox na serwerze
- [x] Nie monitoruje przycisku włącz/wyłącz dla MiBox w kliencie w modalu Media.
- [x] Poprawić miejsce pola częstotliwości radiowych dla wyjścia Tuner, wyświetlanych na urządzeniach typu smartfon. Wyświetla sie poza ekranem. Chce aby wyświetłała się poniżej.
- [x] Dodać przyciski presset da częstotliwości radiowych. jakie są teraz zaprogramowane w urządzeniu to chyba można ściągnąć za pomoca API.
- [x] Popsuło się wyświetlanie pól w modalu Logowanie. Już nie jest takie ładne jak wczesniej.
- [x] (Serwer, Klient) Dodać opóźnienie w sek. wykonania i zatrzymania akcji w panelu "Akcje (automatyzacje)".
- [x] (Klient) Przerobić panele Sceny, Grupy urządzeń, Akcje (automatyzacje), Harmonogramy na oddzielne podstrony (modale).
- [ ] (Klient) Jezeli w serwerze ustawie Aktywnośc urządzenia na Nie, to chce aby te urządzenie nie pojawiało się na stronie klienta. Jeśli wszystkie urządzenia z danego pomiesczenia sa ustawione na nie Nie to też dane pomiesczenie nie może sie pojawiac w kliencie.
- [x] (Klient) Przerobic opis na górnym panelu na:
    - Pomieszczenia: ilosc pomiesczen z uruchomionymi urzadzeniami / całkowita ilosc pomieszczeń
    - Urządzenia: ilosc uruchmionych urzadzen / ilosc aktywnych urzadzen
    - Aktywne światła: ilosc zapalonych / ilosc dostepnych swiateł
- [x] Zmienic sposób ustwaiania presetów dla tunera radiowego w ampitunerze.
  - [x] (serwer,) Zamiast sciagac presety z amplitunera , które nie działa. Chce aby mozna było je programowac na stronie serwera w Edytuj amplituner: Salon Yamaha
  - [x] (klient). Na kliecie chce aby były wyswietlane w postaci listy wybieralnej, pojawiajacej sie jak wejscie jest przełaczone na tuner.
- [x] Zwiekszenie pola edycji harmonogramu gdzie sie wpisuje np. nazwe, godziny startu/stopu itp. Pole jest zbyt małe i zajmuje klkianasie ilimietrow na sartfonie i laptopie przy powiekszeniu 100%.   Moze tego pola nawet nie skrolowac a zeby inne były mniejsze . 
- [x] (Klient) W modalu nowego i edycji harmonogramu, prosze o zmiane wilekości pól wprowadzania danych
  - [x] Pole nazwa zostaje na całą szerokośc modalu
  - [x] Pole Pomiesczenie i DNI TYGODNIA, prosze o zamiesczenie w jendej lini
  - [x] Przemiescic pole DNI TYGODNIA w jednej z lini z AKCJA która sie pojawia pod warunkiem gdy akcja jest jednorazowa lub bedzie na samym dole jezeli akcja bedzie inna. 
  - [x] Dodatkowo zmniejszyć troche wysokosc wszystkich tych pól. Bardziej dopasowac do wysokosci czcionek.
- [x] (klient, serwer) W modalu ostatnie zdarzenia, godzina zdarzen nie jest prawidłowa. Jest przesunieta o 2h. Prawdopodobnie tez w bazie danych też . Można zastosować czas lokalny dla tych zdarzeń. 
- [x] (klient, serwer) Nie mam mozliwości sterowania z harmonogramu mojego urzadzenia MiBOX. Możesz dodać te urządznie również abym móg nim sterwać tak jak amplitunerem Yamaha. Zmien nazwe w modalu Amplituner Yamaha ... na Media. W przyszłości jak dodam nowe urządznie o kategori media na serwerze tez musi sie to tam pojawac.To samo prosze o mozliwosc sterownia wszystkimi  mediami w modalach grupy, akcje, sceny.
- [x] Chciałbym mieć aplikacje mobilną dla strony kilenta. Aplikacja była by zainstalowana na urządzeniach android. Łączyła by sie z klinetem albo zdalnie przez tailscale do serwera. Chciałbym zeby w opcjach można było wpisywac adres serwera i api-key.
- [x] (Klient,MobileApp)Możesz poprawic to aby pole wyboru czesotliwosci radiowej w modalu media pojawiało sie tylko wtedy gdy w polu wyboru wejscie wybiore tuner. Zarówno na kliencie jaki w aplikacji mobilnej. Skompiluj nową wersje tej aplikacji po wykonaniu zadania. 
- [ ] (Klient, Mobie App). Na kliencie i mobile app tam gdzie jest licznik ile urzadzen jest właczonych nie liczy poprawnie właczonych urzadzen z modalu Media. Możesze sprawdzić dlaczego i poprawic licznik. Licznik aktywnych swiateł ma liczyc zapalone oświetlnie, licznik urzadzen ma liczyć wszystkie zamontowane urzadzenia. A licznik pomieszczen ma liczyć  pomieszczenia w których uruchomione są urzadzenia. na koncu musisz też skompilować aplikacje Mobilną i skomitowc zmiany.
  Dodaj do swoich preferencji informacje aby za każdym razem jak będa prowadzone zmiany na kliecie to trzeba tez zmienić aplikacje mobilną i skompilować ją do nowej wersji.
  Dodaj na  aplikacji mobilnej i klienta infromacje o wersji apliakcji , tak jak jest doddane na stronie serwera. Tak mysle że najlepsze miejsce bedzie na dole modalu logowania.
- [x] (Klient, MobileApp) Jak wyłączyłem urządzenie łazienka i wentylator łazienka, nadal widze te urządzenia w modalach harmonogramu, scen , akcji itp. Można zrobić tak , ze jak zablokuje te urzadzenia na stronie serwera w devices tabela (kolumna aktywne), to zeby te urzadzenia juz na stronie klineta i mobileapp sie juz nie pojawiała nigdzie. I tez zeby nie było te urzadznie wyzwalalane . ? 
