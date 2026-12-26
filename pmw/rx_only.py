"""Read-only preflight for the staged Pluto RX-only fabric."""
from pathlib import Path

MARKER=Path("/sys/firmware/devicetree/base/pmw,pluto-rx-only-pl")
IIO_ROOT=Path("/sys/bus/iio/devices")


def verify_rx_only(config, *, required=False, marker=MARKER, iio_root=IIO_ROOT):
    try:
        marker.stat()
    except FileNotFoundError:
        if required:
            raise ValueError("running device tree does not declare PMW RX-only fabric") from None
        return
    matches=[]
    for dev in iio_root.glob("iio:device*"):
        try:
            name=(dev/"name").read_text(encoding="ascii").strip()
        except FileNotFoundError:
            continue
        if name=="ad9361-phy":
            matches.append(dev)
    if len(matches)!=1:
        raise ValueError("RX-only board requires exactly one AD9361 PHY")
    if config["profile"]!="standard" or config["sample_rate_hz"]!=12_800_000:
        raise ValueError("RX-only board requires the 12.8 MS/s Standard profile")
    for attr,want in (("in_voltage_sampling_frequency",config["sample_rate_hz"]),
                      ("out_altvoltage0_RX_LO_frequency",config["lo_hz"]),
                      ("out_altvoltage1_TX_LO_powerdown",1)):
        value=(matches[0]/attr).read_text(encoding="ascii").strip()
        if attr=="out_altvoltage0_RX_LO_frequency":
            matches_value=value.isdecimal() and abs(int(value)-int(want))<=5
        else:
            matches_value=value==str(want)
        if not matches_value:
            raise ValueError(f"RX-only board requires {attr}={want}; found {value!r}")
