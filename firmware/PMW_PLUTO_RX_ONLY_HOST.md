# Inert RX-only Pluto host contract

> Актуально 26.12.2026: Действующий RAM образ Area06/30 на RX-only Pluto. Сохраняются RF safety guards, TX LO powered down, autostart только после preflight. Проверка полного текущего образа на физическом приборе открыта. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Do not install this device tree or flash the board from this material alone.
`pmw_pluto_rx_only.dtsi` must be included at DTS source build time after the
stock Pluto board include at the pinned ADI Linux revision. It is not a
runtime overlay. The stock AXI ADC remains at `0x79020000` for AD9361 RX
interface tuning; remove its stock DMA and decimation properties, disable
the removed stock RX/TX DMA and DDS nodes, and tune RX only. The PMW HP0
DMA, AXI-Lite address, IRQ, profile ID, DT matching and DMA transport are
unchanged. Retain the separate PMW board DT requirements for the new DMA.

Before a future approved hardware run, configure the retained
`ad9361-phy` through the trusted local IIO interface while PMW is stopped:
set `in_voltage_sampling_frequency` to `12800000` and
`out_altvoltage0_RX_LO_frequency` to the resolved plan's integer `lo_hz`.
Also set only the safety control `out_altvoltage1_TX_LO_powerdown` to `1`.
Read back all three values; the factory ADI DTS defaults to 30.72 MS/s, not
PMW's rate. Do not configure TX frequency, gain, or sample buffers. Inspect RX tune logs, clock and real
sample cadence, and verify LO/passband against a known stimulus. Matching
software attributes are not RF verification; marine tuning outside stock
specifications still requires the existing explicit bench confirmation.

On an approved board use the existing Standard bench invocation with
`--input-format dma_pages --bench-route-control <matching sysfs routes path>
--confirm-bench-rf-configured --rx-only-board`, plus `--standard-capacity 30`
when using the Standard 30 profile. The launcher passes options through.
The service reads the live DTS marker, the unique PHY sampling frequency
actual RX LO, and TX LO powerdown state before programming routes. It never writes IIO attributes.
No device access, Linux boot, RF tuning, or live DMA was tested for this staged
contract.
