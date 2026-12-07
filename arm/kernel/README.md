# Kernel bench compile gate
The ring driver is built-in only. Compile it against the pinned ADI Linux tree before adding a device-tree node. No stock DMA channel may be rebound. The ADC and processing reset acknowledgment and AXI clock arrangement must be verified before enabling the node.
