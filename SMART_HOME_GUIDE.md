# Przewodnik: Inteligentny Dom na Szynie DIN (Python + Modbus/REST)

Ten dokument opisuje kompleksową architekturę systemu Smart Home opartego na przewodowych oraz bezprzewodowych modułach we/wy, standardzie Modbus TCP oraz czujnikach temperatury, zintegrowanych z autorską aplikacją we Flasku.

---

## 1. Szczegółowe Porównanie Sprzętu (Hardware Comparison)

### Moduły w wersji rozproszonej.
* **BleBox**: Działa w sieci WiFi 2.4GHz i posiada własne API. W Twojej bazie danych Device będzie obsługiwany przez protokół rest_http. Idealnie wpisuje się w strategię Fetch API dla akcji typu „włącz światło”

* **Zamel Supla**: Podobnie jak BleBox, opiera się na WiFi, ale jest systemem o charakterze open-source. Komunikacja z Twoim Flaskiem może odbywać się przez MQTT (który Twój system również przewiduje) lub przez Cloud API.Supla oferuje bardzo szeroki wachlarz urządzeń na szynę DIN, co zbliża ją do rekomendowanych w źródłach rozwiązań takich jak Kincony.



### Moduły centrane do rozdzielnicy (szyna DIN) pod kątem Modbus TCP i czujników DS18B20.

* **Sterownik FATEK PLC FBs-60MCJ2-AC**
* **Kincony KC868-A16**
* **Waveshare Modbus POE Relay**
* **Shelly Pro 4PM**



Porównanie modułow centralnych:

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
	* Zarządznie użytkownikami , tworzenie kont użytkowników.
	* Dane domu.
	* Nazwy pomiesczeń.
	* Nazwy i adresy komunikacji urządzeń,  przypisanie ich do pomieszczeń.
	* Zarządzanie urządzeniami, ich przypisaniem do pomieszczeń. Jak mają sie wyświetlać na aplikacji 		klienckiej.
	* Przechowywanie danych z harmonogramów.
	* Logowanie zdarzeń jak alarmy, powiadomienia, stany urządzeń, wskazania czujników.


* **Aplikacja kilencka** komunikująca się z serwerem. Ma ona za zadanie wyświetlanie i sterowanie:
	* Wizualizacja (CSS Grid)
	* Sterowanie oświetleniem.
	* Sterowanie grzejnikowymi siłownikami termolektrycznymi.
	* Odbieranie danych z czujników temperatury.
	* Sterowanie bramami garazowymi.
	* Sterowanie urządzeniami według harmonogramu, zarządzanie harmonogramem.
	* Wyświetlanie, zarządznie i sterownie OZE i HVAC, CO, CWU.
	* Wyświetlanie danych z merinków energii.
	* Wyświetlanie CCTV.


### Dodatkowe właściwości
  
* **Dostęp zdalny** aby zapewnić sterowanie domem, poza zasięgiem domowej sieci WIFI (najlepiej działający bez zewnetrznego IP). Ale wszystkie dane musza się znajdowac na serwerze domowym!.
* Działanie przycisków z podrzymaniem (**bistabilne**) z podświetleniem.
* Działanie przycisków bez potrzymania (**monostabilne**).  
* Komunikacja z urządzeniami poprzez protokóły **http rest**, **Modbus TCP**, **MQTT**,.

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

#### Przykład wdrożenia tabeli pośredniczączej ScheduleDevices w kodzie SQLAlchemy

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
*   **Frontend:** HTML5, CSS3 (z wykorzystaniem **CSS Grid** dla responsywnego układu kaflowego).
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
