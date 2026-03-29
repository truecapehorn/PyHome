from __future__ import annotations

import socket
import time
import xml.etree.ElementTree as ET

import requests

from . import comm_logger as _cl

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
_YNCA_PORT = 50000
_YNCA_TIMEOUT = 3.0


def _build_url(ip: str, port: int) -> str:
    return f"http://{ip}:{port}{_CTRL_PATH}"


def send_command(ip: str, port: int, xml_body: str) -> str:
    """Wysyła komendę XML do amplitunera i zwraca treść odpowiedzi."""
    url = _build_url(ip, port)
    headers = {"Content-Type": "text/xml"}
    try:
        response = requests.post(url, data=xml_body.encode("utf-8"), headers=headers, timeout=_TIMEOUT)
        response.raise_for_status()
    except Exception as exc:
        _cl.log_yamaha_cmd(f"{ip}:{port}", xml_body[:100], str(exc), ok=False)
        raise

    is_err = 'rsp="3"' in response.text or "RC>3" in response.text
    if is_err:
        _cl.log_yamaha_cmd(f"{ip}:{port}", xml_body[:100], response.text[:120], ok=False)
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
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "[Yamaha] get_status błąd dla %s:%s – %s", amp.ip_address, amp.port, exc
        )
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
    amp_label = f"{getattr(amp, 'name', amp.ip_address)} ({amp.ip_address}:{amp.port})"
    try:
        send_command(amp.ip_address, amp.port, xml)
        _cl.log_yamaha_cmd(amp_label, f"SET Power={normalized}", "OK", ok=True)
    except Exception as exc:
        _cl.log_yamaha_cmd(amp_label, f"SET Power={normalized}", str(exc), ok=False)
        raise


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
    amp_label = f"{getattr(amp, 'name', amp.ip_address)} ({amp.ip_address}:{amp.port})"
    try:
        send_command(amp.ip_address, amp.port, xml)
        _cl.log_yamaha_cmd(amp_label, f"SET Volume={pct}% (api={val})", "OK", ok=True)
    except Exception as exc:
        _cl.log_yamaha_cmd(amp_label, f"SET Volume={pct}% (api={val})", str(exc), ok=False)
        raise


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
    amp_label = f"{getattr(amp, 'name', amp.ip_address)} ({amp.ip_address}:{amp.port})"
    try:
        send_command(amp.ip_address, amp.port, xml)
        _cl.log_yamaha_cmd(amp_label, f"SET Input={input_name}", "OK", ok=True)
    except Exception as exc:
        _cl.log_yamaha_cmd(amp_label, f"SET Input={input_name}", str(exc), ok=False)
        raise


def _ynca_command(ip: str, cmd: str) -> str:
    """Wysyła pojedynczą komendę YNCA przez TCP (port 50000) i zwraca odpowiedź."""
    import logging
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(_YNCA_TIMEOUT)
    try:
        s.connect((ip, _YNCA_PORT))
        s.send((cmd + "\r\n").encode())
        time.sleep(0.3)
        data = b""
        try:
            while True:
                chunk = s.recv(512)
                if not chunk:
                    break
                data += chunk
                if b"\r\n" in chunk:
                    break
        except socket.timeout:
            pass
        resp = data.decode(errors="replace").strip()
        logging.getLogger(__name__).debug("[YNCA] %s → %s", cmd, resp)
        return resp
    finally:
        s.close()


def set_tuner_freq(amp, freq_mhz: str) -> None:
    """Ustawia częstotliwość tunera FM przez YNCA TCP (port 50000).
    YNCA przyjmuje wartość MHz × 100 jako integer (np. 100.0 MHz → 10000).
    Przed nastawą częstotliwości przełącza pasmo na FM.
    """
    import logging
    try:
        freq_val = int(round(float(freq_mhz) * 100))
    except (TypeError, ValueError):
        return

    logging.getLogger(__name__).debug(
        "[Yamaha] set_tuner_freq %s MHz → YNCA val=%d", freq_mhz, freq_val
    )
    # Ustaw pasmo FM (zmienia też Search_Mode na Tuning)
    _ynca_command(amp.ip_address, "@TUN:BAND=FM")
    time.sleep(0.3)
    # Ustaw częstotliwość
    _ynca_command(amp.ip_address, f"@TUN:FMFREQ={freq_val}")


def get_tuner_freq(amp) -> str:
    """Odczytuje aktualną częstotliwość tunera FM przez YNCA (zwraca string MHz, np. '100.0')."""
    import logging, re
    try:
        resp = _ynca_command(amp.ip_address, "@TUN:FMFREQ=?")
        # Odpowiedź: @TUN:FMFREQ=100.00
        m = re.search(r"FMFREQ=([\d.]+)", resp)
        if m:
            return f"{float(m.group(1)):.1f}"
    except Exception as exc:
        logging.getLogger(__name__).debug("[Yamaha] get_tuner_freq YNCA error: %s", exc)
    # Fallback: HTTP XML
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
        freq_el = root.find(".//Tuner/Play_Info/Tuning/Freq/Current/Val")
        if freq_el is not None and freq_el.text:
            return f"{int(freq_el.text) / 100:.1f}"
    except Exception:
        pass
    return getattr(amp, "last_tuner_freq", "100.2") or "100.2"


def get_tuner_freq(amp) -> str:
    """Odczytuje aktualną częstotliwość tunera FM przez YNCA (zwraca string MHz, np. '100.0')."""
    import logging, re
    try:
        resp = _ynca_command(amp.ip_address, "@TUN:FMFREQ=?")
        # Odpowiedź: @TUN:FMFREQ=100.00
        m = re.search(r"FMFREQ=([\d.]+)", resp)
        if m:
            return f"{float(m.group(1)):.1f}"
    except Exception as exc:
        logging.getLogger(__name__).debug("[Yamaha] get_tuner_freq YNCA error: %s", exc)
    # Fallback: HTTP XML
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
        freq_el = root.find(".//Tuner/Play_Info/Tuning/Freq/Current/Val")
        if freq_el is not None and freq_el.text:
            return f"{int(freq_el.text) / 100:.1f}"
    except Exception:
        pass
    return getattr(amp, "last_tuner_freq", "100.2") or "100.2"


def get_fm_presets(amp) -> list[dict]:
    """Zwraca listę zaprogramowanych presetów FM z amplitunera.

    Próbuje odczytać presety przez HTTP XML API.
    Zwraca listę słowników: [{'num': 1, 'name': 'RMF FM', 'freq': '96.4'}, ...]
    Presety z pustą nazwą i częstotliwością 0 są pomijane.
    """
    import logging, re
    log = logging.getLogger(__name__)
    presets = []

    # Metoda 1: XML API – żądanie listy programów FM
    xml = (
        '<YAMAHA_AV cmd="GET">'
        "<Tuner>"
        "<Preset>"
        "<Preset_Sel_Item>GetParam</Preset_Sel_Item>"
        "</Preset>"
        "</Tuner>"
        "</YAMAHA_AV>"
    )
    try:
        raw = send_command(amp.ip_address, amp.port, xml)
        root = ET.fromstring(raw)
        items = root.findall(".//Tuner/Preset/Preset_Sel_Item/Item")
        for item in items:
            num_el = item.find("Preset_Sel")
            freq_el = item.find("Param")
            name_el = item.find("Title")
            if num_el is None or freq_el is None:
                continue
            freq_raw = (freq_el.text or "").strip()
            try:
                freq_mhz = f"{int(freq_raw) / 100:.1f}"
                if freq_mhz == "0.0":
                    continue
            except (ValueError, TypeError):
                freq_mhz = freq_raw
            name = (name_el.text or "").strip() if name_el is not None else ""
            num = (num_el.text or "").strip()
            presets.append({"num": num, "name": name or f"Preset {num}", "freq": freq_mhz})
        if presets:
            return presets
    except Exception as exc:
        log.debug("[Yamaha] get_fm_presets XML error: %s", exc)

    # Metoda 2: YNCA – iteracja przez presety 1-40
    try:
        for i in range(1, 41):
            try:
                resp = _ynca_command(amp.ip_address, f"@TUN:FMPRESET={i}")
                # Odpowiedź dla ustawienia presetu: @TUN:FMFREQ=xxxxx
                freq_match = re.search(r"FMFREQ=([\d.]+)", resp or "")
                if freq_match:
                    freq_val = float(freq_match.group(1))
                    if freq_val > 0:
                        freq_mhz = f"{freq_val:.1f}"
                        presets.append({"num": str(i), "name": f"Preset {i}", "freq": freq_mhz})
            except Exception:
                break
        if presets:
            return presets
    except Exception as exc:
        log.debug("[Yamaha] get_fm_presets YNCA error: %s", exc)

    return presets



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
    amp_label = f"{getattr(amp, 'name', amp.ip_address)} ({amp.ip_address}:{amp.port})"
    try:
        send_command(amp.ip_address, amp.port, xml)
        _cl.log_yamaha_cmd(amp_label, f"SET Mute={state}", "OK", ok=True)
    except Exception as exc:
        _cl.log_yamaha_cmd(amp_label, f"SET Mute={state}", str(exc), ok=False)
        raise


def _pct_to_api(pct: int) -> int:
    """Konwertuje skalę 0–100 na wartość API (dziesiąte części dB, krok 5 = 0,5 dB)."""
    clamped = max(0, min(100, int(pct)))
    db_10 = int(-800 + 9.6 * clamped)
    return round(db_10 / 5) * 5


def _api_to_pct(val: int) -> int:
    """Konwertuje wartość API (dziesiąte części dB) na skalę 0–100."""
    pct = (int(val) + 800) / 9.6
    return max(0, min(100, round(pct)))
