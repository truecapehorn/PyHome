# Preferencje agenta — kopia pamięci

## Git
- Po każdej zmianie w plikach projektu automatycznie wykonuj commit.
- **Każde usprawnienie/poprawkę commituj osobno** — jeden commit = jedno usprawnienie/poprawka.
- Wiadomość commita powinna krótko opisywać co zostało zmienione **po polsku**.
- **Jedno repo** dla całego projektu w `c:\Users\truec\python_scripts\CyberTap\` — branch **main**.
- Nie ma już oddzielnych repo w CyberTapServer/ i CyberTapClient/.
- **NIE wypychaj zmian na GitHub** (`git push`) — tylko lokalne commity.

## Dokumentacja
- Przy każdej **ważnej zmianie funkcjonalności** aktualizuj główny `README.md`:
  - Dodaj krótki opis zmiany do sekcji **„Ostatnie usprawnienia"** (na końcu pliku).
  - Zaktualizuj datę: `*Ostatnia aktualizacja: DD MMMM RRRR*`.
  - Format wpisu: `- **[Component] Tytuł zmiany:** krótki opis (1-2 zdania).`
  - Component = `Client`, `Server` lub `Client+Server` (w zależności gdzie wprowadzono zmiany)
