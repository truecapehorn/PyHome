from yeelight import discover_bulbs, Bulb

# 1. Wyszukaj wszystkie żarówki w sieci lokalnej
bulbs_found = discover_bulbs()

print(f"Znaleziono urządzeń: {len(bulbs_found)}\n")

# 2. Wyświetl listę znalezionych żarówek
for info in bulbs_found:
    print(f"IP: {info['ip']}")
    print(f"Model: {info['capabilities']['model']}")
    print(f"Aktualna jasność: {info['capabilities']['bright']}%")
    print("-" * 20)

# 3. Sterowanie pierwszą znalezioną żarówką
if bulbs_found:
    # Pobieramy IP pierwszej żarówki z listy
    first_bulb_ip = bulbs_found[0]['ip']
    bulb = Bulb(first_bulb_ip)
    
    # Przykładowa akcja: Mignięcie (włącz i wyłącz)
    bulb.turn_on()
    print("Włączono pierwszą znalezioną żarówkę!")
else:
    print("Nie znaleziono żadnych żarówek. Upewnij się, że tryb LAN Control jest włączony.")
