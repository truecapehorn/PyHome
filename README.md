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

## Konfiguracja

- Konfiguracja serwera znajduje się w `server/.env.example`.
- Klient może korzystać ze statycznego `client/src/config.js` albo z dynamicznej konfiguracji generowanej przez `client/run.py`.
- Domyślny tryb integracji z urządzeniami to `mock`, dzięki czemu UI i logika działają bez fizycznego sprzętu.
- Aby próbować wysyłać komendy do BleBox, ustaw `PYHOME_DEVICE_BRIDGE_MODE=live`.

## Podział ról aplikacji

- `Server` - konfiguracja domu, urządzeń, scen i harmonogramów; baza danych; API; harmonogramy; integracje sprzętowe.
- `Client` - codzienna obsługa domu z poziomu tabletu lub panelu ściennego: sterowanie światłami, scenami i odczyt stanu.

## Ważne ograniczenie

Tryb `live` korzysta z warstwy HTTP przygotowanej pod lokalną integrację BleBox, ale konkretne ścieżki API mogą wymagać dopasowania do Twojej wersji firmware i modeli urządzeń. W trybie `mock` cała logika działa lokalnie na bazie danych i jest bezpieczna do rozwoju UI oraz backendu.
