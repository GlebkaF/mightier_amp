#!/usr/bin/env python3
"""Generate NUX preset QR code from JSON.

The original application stores presets as opaque byte arrays.  This script
allows describing a preset in a human friendly JSON form (selecting amp,
effects and their parameters) and produces a MightyAmp compatible QR code.

Minimal preset structure::

    {
        "product_id": <int>,
        "version": <int>,
        "amp": {"type": "Twin Verb", "gain": 80, ...},
        "mod": {"type": "Chorus", "enabled": true, "rate": 64, ...},
        "delay": {...},
        "reverb": {...},
        "efx": {...},
        "cab": {...},
        "noise_gate": {...}
    }

Instead of manually providing a byte payload the preset is described by effect
names and 7‑bit parameter values (0‑127).  The script converts this structure
to the same byte payload used by the app, encodes it in base64 and prefixes the
result with ``"nux://MightyAmp:"`` before generating a QR code.
"""

import argparse
import base64
import json

try:
    import qrcode
except ImportError as exc:
    raise SystemExit(
        "This script requires the 'qrcode' package. Install it with 'pip install qrcode[pil]'"
    ) from exc


NUX_QR_PREFIX = "nux://MightyAmp:"  # Taken from QrUtils.nuxQRPrefix in the app


# ---------------------------------------------------------------------------
# Effect type mappings extracted from the Flutter application
# ---------------------------------------------------------------------------

AMP_TYPES_V1 = {
    "Twin Verb": 0,
    "JZ 120": 1,
    "Tweed Dlx": 2,
    "Plexi": 3,
    "Top Boost 30": 4,
    "Lead 100": 5,
    "Fireman": 6,
    "DIE VH4": 7,
    "Recto": 8,
    "Optima": 9,
    "Stageman": 10,
    "MLD": 11,
    "AGL": 12,
}

AMP_TYPES_V2 = {
    "Jazz Clean": 0,
    "Deluxe Rvb": 1,
    "Twin Rvb": 2,
    "Class A30": 3,
    "Brit 800": 4,
    "1987x50": 5,
    "Fireman HBE": 6,
    "Dual Rect": 7,
    "DIE VH4": 8,
    "AGL": 9,
    "Starlift": 10,
    "MLD": 11,
    "Stageman": 12,
}

MOD_TYPES_V1 = {
    "Phaser": 0,
    "Chorus": 1,
    "ST Chorus": 2,
    "Flanger": 3,
    "U-Vibe": 4,
    "Tremolo": 5,
}

MOD_TYPES_V2 = {
    "PH 100": 0,
    "CE-1": 1,
    "ST Chorus": 2,
    "SCF": 3,
    "U-Vibe": 4,
    "Tremolo": 5,
}

DELAY_TYPES_V1 = {
    "Analog Delay": 0,
    "Tape Echo": 1,
    "Digital Delay": 2,
    "Ping Pong": 3,
}

DELAY_TYPES_V2 = {
    "Analog Delay": 0,
    "Digital Delay": 1,
    "Mod Delay": 2,
    "Ping Pong": 3,
}

REVERB_TYPES_V1 = {
    "Room": 0,
    "Hall": 1,
    "Plate": 2,
    "Spring": 3,
    "Shimmer Reverb": 4,
}

REVERB_TYPES_V2 = {
    "Room": 0,
    "Hall": 1,
    "Plate": 2,
    "Spring": 3,
}

EFX_TYPES_V1 = {
    "Touch Wah": 0,
    "Uni Vibe": 1,
    "Tremolo": 2,
    "Phaser": 3,
    "Boost": 4,
    "T Screamer": 5,
    "Bass TS": 6,
    "3 Band EQ": 7,
    "Muff Fuzz": 8,
    "Crunch": 9,
    "Red Dist": 10,
    "Morning Drive": 11,
    "Dist One": 12,
}

EFX_TYPES_V2 = {
    **EFX_TYPES_V1,
    "PH 100": 3,
    "ST Singer": 4,
    "Katana": 6,
    "Red Dirt": 10,
    "Rose Comp": 13,
}

CABINET_TYPES = {
    "V1960": 0,
    "A212": 1,
    "BS410": 2,
    "DR112": 3,
    "GB412": 4,
    "JZ120": 5,
    "TR212": 6,
    "V412": 7,
    "AGL DB810": 8,
    "AMP SV810": 9,
    "MKB 410": 10,
    "TRC 410": 11,
    "G HBird EG Magnetic": 12,
    "G J15 EG Magnetic": 13,
    "M D45 EG Magnetic": 14,
    "GIB J200 EG Magnetic": 15,
    "GIB J45 EG Magnetic": 16,
    "TL 314 EG Magnetic": 17,
    "M HD28 EG Magnetic": 18,
}


class PlugAirIndex:
    """Indices of parameters in Plug/Air preset payload."""

    ngenable = 0
    ngthreshold = 1
    ngsustain = 2
    efxenable = 3
    efxtype = 4
    efxvar1 = 5
    efxvar2 = 6
    efxvar3 = 7
    ampenable = 8
    amptype = 9
    ampgain = 10
    amplevel = 11
    ampbass = 12
    ampmid = 13
    amptreble = 14
    amptone = 15
    cabenable = 16
    cabtype = 17
    cabgain = 18
    modenable = 19
    modtype = 20
    modrate = 21
    moddepth = 22
    modmix = 23
    delayenable = 24
    delaytype = 25
    delaytime = 26
    delayfeedback = 27
    delaymix = 28
    reverbenable = 29
    reverbtype = 30
    reverbdecay = 31
    reverbdamp = 32
    reverbmix = 33


def _get_value(obj: dict, key: str, default: int = 0) -> int:
    value = int(obj.get(key, default))
    if not 0 <= value <= 127:
        raise ValueError(f"Parameter '{key}' out of range 0-127")
    return value


def _build_plug_air_payload(preset: dict) -> bytes:
    """Construct raw payload for Plug/Air style devices from human JSON."""

    version = int(preset.get("version", 0))
    amps = AMP_TYPES_V2 if version else AMP_TYPES_V1
    mods = MOD_TYPES_V2 if version else MOD_TYPES_V1
    delays = DELAY_TYPES_V2 if version else DELAY_TYPES_V1
    reverbs = REVERB_TYPES_V2 if version else REVERB_TYPES_V1
    efxs = EFX_TYPES_V2 if version else EFX_TYPES_V1

    data = [0] * 40

    # Noise gate
    ng = preset.get("noise_gate", {})
    data[PlugAirIndex.ngenable] = 1 if ng.get("enabled") else 0
    data[PlugAirIndex.ngthreshold] = _get_value(ng, "threshold")
    data[PlugAirIndex.ngsustain] = _get_value(ng, "sustain")

    # EFX/drive
    efx = preset.get("efx", {})
    if efx:
        data[PlugAirIndex.efxenable] = 1 if efx.get("enabled", True) else 0
        if "type" in efx:
            try:
                data[PlugAirIndex.efxtype] = efxs[efx["type"]]
            except KeyError:
                raise ValueError(f"Unknown efx type '{efx['type']}'")
        data[PlugAirIndex.efxvar1] = _get_value(efx, "var1")
        data[PlugAirIndex.efxvar2] = _get_value(efx, "var2")
        data[PlugAirIndex.efxvar3] = _get_value(efx, "var3")

    # Amplifier
    amp = preset.get("amp") or {}
    if not amp:
        raise ValueError("Preset must contain an 'amp' section")
    data[PlugAirIndex.ampenable] = 1 if amp.get("enabled", True) else 0
    try:
        data[PlugAirIndex.amptype] = amps[amp["type"]]
    except KeyError:
        raise ValueError(f"Unknown amp type '{amp.get('type')}'")
    data[PlugAirIndex.ampgain] = _get_value(amp, "gain")
    data[PlugAirIndex.amplevel] = _get_value(amp, "level")
    data[PlugAirIndex.ampbass] = _get_value(amp, "bass")
    data[PlugAirIndex.ampmid] = _get_value(amp, "mid")
    data[PlugAirIndex.amptreble] = _get_value(amp, "treble")
    data[PlugAirIndex.amptone] = _get_value(amp, "tone")

    # Cabinet
    cab = preset.get("cab", {})
    if cab:
        data[PlugAirIndex.cabenable] = 1 if cab.get("enabled", True) else 0
        if "type" in cab:
            try:
                data[PlugAirIndex.cabtype] = CABINET_TYPES[cab["type"]]
            except KeyError:
                raise ValueError(f"Unknown cabinet type '{cab['type']}'")
        data[PlugAirIndex.cabgain] = _get_value(cab, "gain")

    # Modulation
    mod = preset.get("mod", {})
    if mod:
        data[PlugAirIndex.modenable] = 1 if mod.get("enabled", True) else 0
        if "type" in mod:
            try:
                data[PlugAirIndex.modtype] = mods[mod["type"]]
            except KeyError:
                raise ValueError(f"Unknown mod type '{mod['type']}'")
        data[PlugAirIndex.modrate] = _get_value(mod, "rate")
        data[PlugAirIndex.moddepth] = _get_value(mod, "depth")
        data[PlugAirIndex.modmix] = _get_value(mod, "mix")

    # Delay
    dly = preset.get("delay", {})
    if dly:
        data[PlugAirIndex.delayenable] = 1 if dly.get("enabled", True) else 0
        if "type" in dly:
            try:
                data[PlugAirIndex.delaytype] = delays[dly["type"]]
            except KeyError:
                raise ValueError(f"Unknown delay type '{dly['type']}'")
        data[PlugAirIndex.delaytime] = _get_value(dly, "time")
        data[PlugAirIndex.delayfeedback] = _get_value(dly, "feedback")
        data[PlugAirIndex.delaymix] = _get_value(dly, "mix")

    # Reverb
    rvb = preset.get("reverb", {})
    if rvb:
        data[PlugAirIndex.reverbenable] = 1 if rvb.get("enabled", True) else 0
        if "type" in rvb:
            try:
                data[PlugAirIndex.reverbtype] = reverbs[rvb["type"]]
            except KeyError:
                raise ValueError(f"Unknown reverb type '{rvb['type']}'")
        data[PlugAirIndex.reverbdecay] = _get_value(rvb, "decay")
        data[PlugAirIndex.reverbdamp] = _get_value(rvb, "damp")
        data[PlugAirIndex.reverbmix] = _get_value(rvb, "mix")

    return bytes(data)


def _extract_payload(preset_json: dict) -> bytes:
    """Return payload bytes from ``preset_json``.

    The preset can either provide the raw payload using ``data_hex`` or
    ``data_b64`` (legacy), or describe the preset via human friendly fields
    like ``amp``/``mod``/``delay`` etc.
    """

    if "data_hex" in preset_json or "data_b64" in preset_json:
        if "data_hex" in preset_json:
            data_hex = preset_json["data_hex"]
            if not isinstance(data_hex, str) or not data_hex:
                raise ValueError("'data_hex' must be a non-empty string")
            try:
                return bytes.fromhex(data_hex.replace(" ", ""))
            except ValueError as exc:
                raise ValueError("'data_hex' must contain only hexadecimal characters") from exc
        data_b64 = preset_json["data_b64"]
        if not isinstance(data_b64, str) or not data_b64:
            raise ValueError("'data_b64' must be a non-empty string")
        try:
            return base64.b64decode(data_b64, validate=True)
        except Exception as exc:
            raise ValueError("'data_b64' is not valid base64") from exc

    # Structured preset
    return _build_plug_air_payload(preset_json)


def preset_json_to_qr_string(preset_json: dict) -> str:
    """Convert preset JSON to QR string used by MightyAmp."""
    required = {"product_id", "version"}
    missing = required - preset_json.keys()
    if missing:
        raise ValueError(
            f"Preset JSON missing required keys: {', '.join(sorted(missing))}"
        )

    body = _extract_payload(preset_json)
    payload_bytes = bytes([int(preset_json["product_id"]), int(preset_json["version"])]) + body
    b64 = base64.b64encode(payload_bytes).decode("ascii")
    return f"{NUX_QR_PREFIX}{b64}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate QR code from preset JSON")
    parser.add_argument("preset", help="Path to preset JSON file")
    parser.add_argument("--output", "-o", help="Save QR code PNG to this path")
    args = parser.parse_args()

    with open(args.preset, "r", encoding="utf8") as fh:
        preset = json.load(fh)

    qr_string = preset_json_to_qr_string(preset)
    qr = qrcode.QRCode(border=2)
    qr.add_data(qr_string)
    qr.make(fit=True)
    qr.print_ascii(invert=True)  # Display QR in terminal
    if args.output:
        img = qr.make_image(fill_color="black", back_color="white")
        img.save(args.output)
        print(f"Saved QR to {args.output}")
    print("\nQR data:", qr_string)


if __name__ == "__main__":
    main()
