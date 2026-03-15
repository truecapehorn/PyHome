<<<<<<< HEAD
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

## Podział ról aplikacji

- `Server` - konfiguracja domu, urządzeń, scen i harmonogramów; baza danych; API; harmonogramy; integracje sprzętowe.
- `Client` - codzienna obsługa domu z poziomu tabletu lub panelu ściennego: sterowanie światłami, scenami i odczyt stanu.

## Ważne ograniczenie

Tryb `live` korzysta z warstwy HTTP przygotowanej pod lokalną integrację BleBox, ale konkretne ścieżki API mogą wymagać dopasowania do Twojej wersji firmware i modeli urządzeń. W trybie `mock` cała logika działa lokalnie na bazie danych i jest bezpieczna do rozwoju UI oraz backendu.

*Ostatnia aktualizacja: 15 marca 2026*

## Ostatnie usprawnienia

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

- [x] Trzeba też pole wyboru "Protokół" na stronie edycji urzadzen zrobić wybieralne
  - (rest_http, Modbus TCP). 
- [x] Tak samo trzeba zmienic na wybieralne pole wyboru "Model kontrolera".  
  - (Fatek PLC, wLightBox, wLightBoxS, dimmerBox, switchBox, switchBoxD, switchBox Light, shutterBox, shutterBoxDC, gateBox, gateBoxPro, doorBox, airSensor, tempSensor, humiditySensor, rainSensor, windSensor, proximitySensor, openSensor, inputSensor, inBox, actionBox, uRemote, sRemote, µWiFi.).

- [x] Przeniesc pola w edycji urządzenia. ma byc w tej kolejności:
  - dla Modbus TCP: Nazwa, Pomieszczenie, Tryb Przycisku, Model kontrolera, Nazwa Kontrolera, Protokół,Ip, Port , Obszar Modbus, Adres Rejestru (Modbus), Priorytet. 
  - A dla rest_http:  Nazwa, Pomieszczenie, Tryb Przycisku, Model kontrolera, Nazwa Kontrolera, Protokół,Ip, Port , Kanał, Priorytet. 

- [x] Zmienić pole Pomieszczenie w urządzeniach na pole, w którym można samemu wpisac wartość.
- [x] Dodać możliwość sterowania żarówka Yeelight LED Bulp 1S (192.168.1.210 port:55443). Jest to biała żarówka typu dimmer. Dodać do pola wybieralnego Model Kontrolera.
- [ ] Zrobić nowy program ze stroną http. Program bedzie prostym symulatorem Modbus Slave Simulator (Serwer) do testowania PyHome.
- [x] Po stronie klienta. 
  - Przeniesc Harmonogramy do innego okna.
  - Przenieśc Ostanie zdarzenia do innego okna
  - Dodac odnośniki na głonej stronie
  - Zrobic tak aby Harmonogramy były edytowalne z poziomu clienta. Dodawanie, edycja, kasowanie .UI takie same jak na kliencie
  - Zrobić aby Sceny tez można było edytowac, kasować, dodawać. UI takie same jak na kliencie
  - Zrobić tak, że jak klinkne na pole czujnika temperatury , to chce aby otwierało sie okno z wykresen temperatury. Chce aby można było wybierać zakres czasowy wykresu. 
- [ ] Na kliencie. Przenieść sceny na górę pod linki gdze są harmonogramy i zdarzenia.
- [ ] 
=======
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

## Podział ról aplikacji

- `Server` - konfiguracja domu, urządzeń, scen i harmonogramów; baza danych; API; harmonogramy; integracje sprzętowe.
- `Client` - codzienna obsługa domu z poziomu tabletu lub panelu ściennego: sterowanie światłami, scenami i odczyt stanu.

## Ważne ograniczenie

Tryb `live` korzysta z warstwy HTTP przygotowanej pod lokalną integrację BleBox, ale konkretne ścieżki API mogą wymagać dopasowania do Twojej wersji firmware i modeli urządzeń. W trybie `mock` cała logika działa lokalnie na bazie danych i jest bezpieczna do rozwoju UI oraz backendu.

*Ostatnia aktualizacja: 15 marca 2026*

## Ostatnie usprawnienia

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

- [x] Trzeba też pole wyboru "Protokół" na stronie edycji urzadzen zrobić wybieralne
  - (rest_http, Modbus TCP). 
- [x] Tak samo trzeba zmienic na wybieralne pole wyboru "Model kontrolera".  
  - (Fatek PLC, wLightBox, wLightBoxS, dimmerBox, switchBox, switchBoxD, switchBox Light, shutterBox, shutterBoxDC, gateBox, gateBoxPro, doorBox, airSensor, tempSensor, humiditySensor, rainSensor, windSensor, proximitySensor, openSensor, inputSensor, inBox, actionBox, uRemote, sRemote, µWiFi.).

- [x] Przeniesc pola w edycji urządzenia. ma byc w tej kolejności:
  - dla Modbus TCP: Nazwa, Pomieszczenie, Tryb Przycisku, Model kontrolera, Nazwa Kontrolera, Protokół,Ip, Port , Obszar Modbus, Adres Rejestru (Modbus), Priorytet. 
  - A dla rest_http:  Nazwa, Pomieszczenie, Tryb Przycisku, Model kontrolera, Nazwa Kontrolera, Protokół,Ip, Port , Kanał, Priorytet. 

- [x] Zmienić pole Pomieszczenie w urządzeniach na pole, w którym można samemu wpisac wartość.
- [x] Dodać możliwość sterowania żarówka Yeelight LED Bulp 1S (192.168.1.210 port:55443). Jest to biała żarówka typu dimmer. Dodać do pola wybieralnego Model Kontrolera.
- [ ] Zrobić nowy program ze stroną http. Program bedzie prostym symulatorem Modbus Slave Simulator (Serwer) do testowania PyHome.
- [ ] Po stronie klienta. 
  - Przeniesc Harmonogramy do innego okna.
  - Przenieśc Ostanie zdarzenia do innego okna
  - Dodac odnośniki na głonej stronie
  - Zrobic tak aby Harmonogramy były edytowalne z poziomu clienta. Dodawanie, edycja, kasowanie .UI takie same jak na kliencie
  - Zrobić aby Sceny tez można było edytowac, kasować, dodawać. UI takie same jak na kliencie
  - Zrobić tak, że jak klinkne na pole czujnika temperatury , to chce aby otwierało sie okno z wykresen temperatury. Chce aby można było wybierać zakres czasowy wykresu. 
>>>>>>> c3f116c9392a2daa4b5c4cc34060426f611312c7
