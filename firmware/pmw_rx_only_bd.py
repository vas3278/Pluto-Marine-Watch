"""Generate PMW RX-only block-design Tcl from the pinned ADI Pluto stock Tcl."""
import hashlib
import re

_STOCK_SHA256 = "da97509b9ffb054b61c142b5cf5ae8affe03cd816a7f3d979a28603c66733476"
_REMOVED = re.compile(
    r"adi_fir_filter_bd\.tcl|axi_tdd|\bTDD_[A-Z_]+|\b(rx_fir_decimator|"
    r"tx_fir_interpolator|decim_slice|interp_slice|cpack|tx_upack|logic_or|logic_or_1|logic_inv)\b"
    r"|axi_ad9361/tx_data_out|axi_ad9361_(adc|dac)_dma|\b(PCW_USE_S_AXI_|S_AXI_)?HP[12](\b|_)",
)


def strip_stock_pluto_bd(text: str) -> str:
    """Strip legacy data planes from the exact stock block design; retain PS/RFIO."""
    text = text.replace("\r\n", "\n")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != _STOCK_SHA256:
        raise ValueError("unrecognized stock Pluto HDL system_bd.tcl; refusing RX-only overlay")
    # Match complete stock Tcl commands, including their backslash continuations.
    kept = []
    cmd = ""
    for line in text.splitlines(keepends=True):
        cmd += line
        if line.rstrip("\n").endswith("\\"):
            continue
        if not _REMOVED.search(cmd):
            kept.append(cmd)
        cmd = ""
    if cmd:
        raise ValueError("unterminated pinned stock command")

    return "".join(kept) + """
# PMW RX-only: retain PHY and ADC/tuning registers. No DDS/TX streaming.
ad_ip_parameter axi_ad9361 CONFIG.DAC_DATAPATH_DISABLE 1
ad_ip_parameter axi_ad9361 CONFIG.TDD_DISABLE 1
foreach input_pin {adc_dovf dac_dunf dac_sync_in dac_data_i0 dac_data_q0
                   dac_data_i1 dac_data_q1 up_dac_gpio_in up_adc_gpio_in} {
  ad_connect axi_ad9361/$input_pin GND
}
# Keep the stock system_top.v port shape. Prevent PL TX pattern and loopback
# modes from reaching the RF chip, even if software selects a TX test source.
# This does not power down or mute the RF TX LO; that remains a host duty.
ad_connect tx_data_out GND
# No external Phaser TDD trigger.
ad_connect txdata_o GND
"""
