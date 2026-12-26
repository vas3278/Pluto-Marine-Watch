# Native ARM transport prototype

> Актуально 26.12.2026: Реальный предыдущий RAM стенд использовал native DMA ingest/page-reader и AIS companion. /arm/ais_rx source, runtime-overlay exact native ELF. Точная post-Area05 версия kernel C и два DMA ELF C отсутствуют; ранняя C extraction prototype ниже не доказывает текущую скорость. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Build on Linux or with the matching Buildroot ARM cross compiler:

```sh
cc -std=c99 -O2 -Wall -Wextra -Werror arm/pmw_dma_extract.c -o pmw_dma_extract
```

The program reads full PMD1 pages from standard input and writes their verified PMW2 payload to standard output. It rejects short pages, wrong version/magic, discontinuous sequence and nonzero status. It flushes each valid page. It does not open a DMA device, handle interrupts, allocate coherent DMA buffers, or replace the Python per-channel adapter.

For a capture file, run the base service with --input capture.pmd1 --input-format dma_pages, or extract with pmw_dma_extract and supply its PMW2 output using --input-format dma_compact. Both require the matching receiver profile. An interrupted or non-record-aligned capture can fail at EOF, by design. For a live driver, any extractor failure must terminate the acquisition epoch, and out-of-band sticky hardware faults must be monitored even when no page arrives. Do not mask failures with an unchecked shell pipeline. The physical Linux DMA adapter is a separate pending component.

The native extractor alone does not remove per-sample processing in Python and does not establish ARM throughput.
