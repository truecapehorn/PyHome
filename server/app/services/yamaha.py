from __future__ import annotations

import xml.etree.ElementTree as ET

import requests

YAMAHA_INPUTS = [
    "HDMI1", "HDMI2", "HDMI3", "HDMI4", "HDMI5", "HDMI6",
    "AV1", "AV2", "AV3", "AV4", "AV5", "AV6",
    "V-AUX",
    "AUDIO1", "AUDIO2", "AUDIO3",
    "TUNER",
    "PHONO",
    "USB",
    "NET RADIO",
]

_CTRL_PATH = "/YamahaRemoteControl/ctrl"
_TIMEOUT = 3.0


def _build_url(ip: str, port: int) -> str:
    return f"http://{ip}:{port}{_CTRL_PATH}"


def send_command(ip: str, port: int, xml_body: str) -> str:
    """Wysyła komendę XML do amplitunera i zwraca treść odpowiedzi."""
    import logging
    url = _build_url(ip, port)
    headers = {"Content-Type": "text/xml"}
    response = requests.post(url, data=xml_body.encode("utf-8"), headers=headers, timeout=_TIMEOUT)
    response.raise_for_status()
    # Loguj jeśli Yamaha zwróciła błąd w XML (rsp!="0")
    if 'rsp="3"' in response.text or "RC>3" in response.text:
        logging.getLogger(__name__).warning(
            "[Yamaha] Błąd odpowiedzi XML | CMD: %s | RSP: %s", xml_body[:120], response.text[:200]
        )
    return response.text


def get_status(amp) -> dict:
    """Odpytuje amplituner o aktualny stan (zasilanie, głośność, wejście, mute)."""
    xml = (
        '<YAMAHA_AV cmd="GET">'
        "<Main_Zone>"
        "<Basic_Status>GetParam</Basic_Status>"
        "</Main_Zone>"
        "</YAMAHA_AV>"
    )
    try:
        raw = send_command(amp.ip_address, amp.port, xml)
        root = ET.fromstring(raw)
        zone = root.find(".//Main_Zone/Basic_Status")

        power_el = zone.find("Power_Control/Power") if zone is not None else None
        power = "on" if (power_el is not None and power_el.text == "On") else "standby"

        vol_el = zone.find("Volume/Lvl/Val") if zone is not None else None
        try:
            volume_api = int(vol_el.text) if vol_el is not None else amp.last_volume
        except (TypeError, ValueError):
            volume_api = amp.last_volume

        mute_el = zone.find("Volume/Mute") if zone is not None else None
        mute = mute_el is not None and mute_el.text == "On"

        input_el = zone.find("Input/Input_Sel") if zone is not None else None
        current_input = input_el.text.strip() if input_el is not None and input_el.text else amp.last_input

        return {
            "power": power,
            "volume_api": volume_api,
            "volume_pct": _api_to_pct(volume_api),
            "input": current_input,
            "mute": mute,
        }
    except Exception:
        return {
            "power": amp.last_power,
            "volume_api": amp.last_volume,
            "volume_pct": _api_to_pct(amp.last_volume),
            "input": amp.last_input,
            "mute": amp.last_mute,
        }


def set_power(amp, power: str) -> None:
    """Ustawia zasilanie: 'on'/'On' → On, wszystko inne → Standby."""
    normalized = "On" if str(power).lower() in {"on", "true", "1"} else "Standby"
    xml = (
        '<YAMAHA_AV cmd="PUT">'
        "<Main_Zone>"
        "<Power_Control>"
        f"<Power>{normalized}</Power>"
        "</Power_Control>"
        "</Main_Zone>"
        "</YAMAHA_AV>"
    )
    send_command(amp.ip_address, amp.port, xml)


def set_volume(amp, pct: int) -> None:
    """Ustawia głośność w skali 0–100 (liniowo, –80 dB do +16 dB)."""
    val = _pct_to_api(pct)
    xml = (
        '<YAMAHA_AV cmd="PUT">'
        "<Main_Zone>"
        "<Volume>"
        "<Lvl>"
        f"<Val>{val}</Val>"
        "<Exp>1</Exp>"
        "<Unit>dB</Unit>"
        "</Lvl>"
        "</Volume>"
        "</Main_Zone>"
        "</YAMAHA_AV>"
    )
    send_command(amp.ip_address, amp.port, xml)


def set_input(amp, input_name: str) -> None:
    """Wybiera wejście sygnałowe."""
    xml = (
        '<YAMAHA_AV cmd="PUT">'
        "<Main_Zone>"
        "<Input>"
        f"<Input_Sel>{input_name}</Input_Sel>"
        "</Input>"
        "</Main_Zone>"
        "</YAMAHA_AV>"
    )
    send_command(amp.ip_address, amp.port, xml)


def set_tuner_freq(amp, freq_mhz: str) -> None:
    """Ustawia częstotliwość tunera FM (np. '100.0' dla 100.0 MHz).
    Yamaha koduje częstotliwość jako integer = MHz × 100 (np. 100.0 MHz → 10000).
    Przed nastawą częstotliwości wymusza wybór pasma FM.
    """
    import logging
    try:
        freq_val = int(round(float(freq_mhz) * 100))
    except (TypeError, ValueError):
        return

    # Krok 1: wybierz pasmo FM
    xml_band = (
        '<YAMAHA_AV cmd="PUT">'
        "<Tuner>"
        "<Play_Control>"
        "<Band>FM</Band>"
        "</Play_Control>"
        "</Tuner>"
        "</YAMAHA_AV>"
    )
    try:
        send_command(amp.ip_address, amp.port, xml_band)
    except Exception as exc:
        logging.getLogger(__name__).warning("[Yamaha] Błąd ustawiania pasma FM: %s", exc)

    import time
    time.sleep(0.3)

    # Krok 2: nastaw częstotliwość
    xml_freq = (
        '<YAMAHA_AV cmd="PUT">'
        "<Tuner>"
        "<Play_Control>"
        "<Tuner_Freq>"
        "<Band>FM</Band>"
        f"<Freq>{freq_val}</Freq>"
        "</Tuner_Freq>"
        "</Play_Control>"
        "</Tuner>"
        "</YAMAHA_AV>"
    )
    logging.getLogger(__name__).debug(
        "[Yamaha] set_tuner_freq %s MHz → val=%d", freq_mhz, freq_val
    )
    send_command(amp.ip_address, amp.port, xml_freq)


def get_tuner_freq(amp) -> str:
    """Odczytuje aktualną częstotliwość tunera FM (zwraca string MHz, np. '100.0')."""
    xml = (
        '<YAMAHA_AV cmd="GET">'
        "<Tuner>"
        "<Play_Info>GetParam</Play_Info>"
        "</Tuner>"
        "</YAMAHA_AV>"
    )
    try:
        raw = send_command(amp.ip_address, amp.port, xml)
        root = ET.fromstring(raw)
        freq_el = root.find(".//Tuner/Play_Info/Tuner_Freq/Freq")
        if freq_el is not None and freq_el.text:
            return f"{int(freq_el.text) / 100:.1f}"
    except Exception:
        pass
    return getattr(amp, "last_tuner_freq", "100.0") or "100.0"


def set_mute(amp, mute: bool) -> None:
    """Włącza lub wyłącza wyciszenie."""
    state = "On" if mute else "Off"
    xml = (
        '<YAMAHA_AV cmd="PUT">'
        "<Main_Zone>"
        "<Volume>"
        f"<Mute>{state}</Mute>"
        "</Volume>"
        "</Main_Zone>"
        "</YAMAHA_AV>"
    )
    send_command(amp.ip_address, amp.port, xml)


def _pct_to_api(pct: int) -> int:
    """Konwertuje skalę 0–100 na wartość API (dziesiąte części dB, krok 5 = 0,5 dB)."""
    clamped = max(0, min(100, int(pct)))
    db_10 = int(-800 + 9.6 * clamped)
    return round(db_10 / 5) * 5


def _api_to_pct(val: int) -> int:
    """Konwertuje wartość API (dziesiąte części dB) na skalę 0–100."""
    pct = (int(val) + 800) / 9.6
    return max(0, min(100, round(pct)))
