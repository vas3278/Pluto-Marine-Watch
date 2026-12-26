# Kernel bench compile gate

> Актуально 26.12.2026: Предыдущий RAM-образ с Linux 5.15.0 и DMA ring загрузился, передавал PCM/IQ и показал реальные ENOBUFS userspace queue. Точное состояние post-Area05 kernel source пока не восстановлено; этот driver source не считать точным исходником загруженного ядра. [Текущий статус](../../docs/AREA06_FULL_BENCH.md).
The ring driver is built-in only. Compile it against the pinned ADI Linux tree before adding a device-tree node. No stock DMA channel may be rebound. The ADC and processing reset acknowledgment and AXI clock arrangement must be verified before enabling the node.

## Standard 04 route-capable bench driver

The epoch-controlled ring driver additionally needs the explicit DT boolean
`pmw,dynamic-routes;`, the existing `pmw,bench-epoch-controlled;` opt-in, the
generated immutable `pmw,profile-id` and a register range of at least 0x20
bytes. These are bench configuration inputs, not an automatically installed
board overlay. Do not bind it to an unmatched bitstream or change RF settings
through the route interface.

Before direct Standard DMA, the receiver service uses the matching DMA
character device's root-only `routes` sysfs control. It requires explicit
confirmation that RF is already configured for the selected plan. The driver
commits and reads back the table before start, rejects mapping writes while
open, and reserves a staged map for the same process that opens the stream.
A reopen requires restaging. See the [epoch protocol](../../protocol/EPOCH_CONTROL.md).
