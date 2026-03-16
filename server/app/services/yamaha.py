import rxv
from flask import current_app

def _get_receiver(device):
    ctrl_url = f"http://{device.ip_address}:80/YamahaRemoteControl/ctrl"
    return rxv.RXV(ctrl_url, model_name=device.controller_model or "RX-V671")

def control_yamaha(device, action, value=None):
    try:
        rx = _get_receiver(device)
        if action == "on":
            rx.on = True
        elif action == "off":
            rx.on = False
        elif action == "toggle":
            rx.on = not rx.on
        elif action == "set_volume":
            if value is not None:
                rx.volume = float(value)
        elif action == "set_input":
            if value:
                rx.input = str(value)
        return "on" if rx.on else "off"
    except Exception as exc:
        current_app.logger.error(f"Yamaha {device.name} error: {exc}")
        raise RuntimeError(f"Yamaha communication error: {exc}")

def get_yamaha_state(device):
    try:
        rx = _get_receiver(device)
        return {
            "state": "on" if rx.on else "off",
            "volume": rx.volume,
            "input": rx.input
        }
    except Exception:
        return {"state": "unknown"}
