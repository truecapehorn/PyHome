#!/bin/bash
# Skrypt startowy dla PyHome
# Uruchamia serwer i klienta w tle

cd /home/pi/python_scripts/PyHome

# Aktywuj środowisko wirtualne
source .venv/bin/activate

# Uruchom serwer
nohup python server/run.py > server.log 2>&1 &

# Czekaj aż serwer wystartuje (port 5001)
echo "Czekam na uruchomienie serwera..."
for i in {1..30}
do
	if nc -z localhost 5001; then
		echo "Serwer uruchomiony!"
		break
	fi
	sleep 1
done

# Uruchom klienta
nohup python client/run.py > client.log 2>&1 &

# Skrypt kończy się, procesy działają w tle
