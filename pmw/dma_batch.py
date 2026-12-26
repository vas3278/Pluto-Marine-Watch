"""Block-oriented PMW2 ingest for the receiver hot path.

The scalar compact decoder and DMAAdapter remain independent reference paths.
Only PMD1-validated page payloads enter the page parser.
"""
from dataclasses import dataclass
import struct

from .dma_adapter import DMAAdapter, VoiceState
from .dma_compact import HEADER, MAGIC, exact


METRIC = struct.Struct("<QQ")


def _header(data, offset=0):
    magic, kind, ch, count, flags, start = HEADER.unpack_from(data, offset)
    if magic != MAGIC or ch >= 128:
        raise ValueError("invalid compact header")
    if kind == 1 and count == 32 and flags == 0:
        return kind, ch, start, flags, 64
    if kind == 2 and count == 32 and flags == 0:
        return kind, ch, start, flags, 192
    if kind == 3 and count == 1 and flags < 32:
        return kind, ch, start, flags, 16
    raise ValueError("invalid compact record")


def _record(data, offset, kind, ch, start, flags, size):
    if kind == 3:
        power, noise = METRIC.unpack_from(data, offset)
        if power >= 1 << 58 or noise >= 1 << 58 or (not flags & 16 and (power or noise)):
            raise ValueError("invalid metric")
        return kind, ch, start, power, noise, flags
    # IQ has no consumer yet. Every packed 24-bit field is valid; verifying
    # record size, kind, route and ordinal needs no per-sample conversion.
    return kind, ch, start, data[offset:offset+size] if kind == 1 else None


def compact_blocks(stream):
    """Read whole PMW2 records from an unpaged stream (no read-ahead)."""
    while (raw := exact(stream, HEADER.size, True)) is not None:
        kind, ch, start, flags, size = _header(raw)
        yield _record(exact(stream, size), 0, kind, ch, start, flags, size)


def compact_page_blocks(payloads, on_page_end=None):
    """Parse PMW2 in validated pages, carrying only one split record."""
    rest = b""
    for payload in payloads:
        data = rest + payload if rest else payload
        end = len(data)
        offset = 0
        while end - offset >= HEADER.size:
            header = _header(data, offset)
            body = offset + HEADER.size
            finish = body + header[-1]
            if finish > end:
                break
            yield _record(data, body, *header)
            offset = finish
        rest = data[offset:]
        if on_page_end is not None:
            on_page_end()
    if rest:
        raise ValueError("truncated compact DMA")


@dataclass
class BatchVoiceState(VoiceState):
    pending_samples: int = 0


class BatchedDMAAdapter(DMAAdapter):
    """Byte spans, exact PCM watermarks and one IQ counter delta per batch."""

    def __init__(self, config, emit_pcm, emit_iq_count=None, emit_metric=None, chunk_samples=160):
        super().__init__(config, emit_pcm, emit_metric=emit_metric, chunk_samples=chunk_samples)
        self.states = {ch: BatchVoiceState() for ch in self.states}
        self.emit_iq_count = emit_iq_count
        self.iq_count = 0

    def flush_iq(self):
        if self.iq_count and self.emit_iq_count is not None:
            self.emit_iq_count(self.iq_count)
        self.iq_count = 0

    def accept_block(self, record):
        kind, ch, start = record[:3]
        if ch >= len(self.routes):
            raise ValueError("invalid DMA route/frame")
        if kind == 3:
            return super().accept(record)
        if kind == 2:
            if ch in self.states:
                raise ValueError("voice channel on digital stream")
            if start != self.last_iq.get(ch, 0):
                raise ValueError("digital IQ discontinuity")
            self.last_iq[ch] = start + 32
            self.iq_count += 32
            return
        if kind != 1:
            raise ValueError("unknown DMA record")
        if ch not in self.states:
            raise ValueError("digital channel on voice stream")
        st = self.states[ch]
        pcm = record[3]
        if start != st.next_index:
            raise ValueError("PCM discontinuity")
        if len(pcm) != 64:
            raise ValueError("invalid compact PCM block")
        # Pending PCM is always newer than the last watermark (drain ran
        # on the preceding record). A new span cannot overtake old pending
        # audio, so check the same limit as the scalar parser before adding it.
        if st.pending_samples + 32 > 512:
            raise ValueError("metric watermark stalled")
        st.pending.append((start, pcm))
        st.pending_samples += 32
        st.next_index += 32
        self.drain(ch, st)

    def drain(self, ch, st, final=False):
        if final:
            raise ValueError("unconfirmed PCM tail")
        if not st.pending or st.last_metric < 0:
            return
        # floor(25*k/8) <= tick iff k <= floor((8*(tick+1)-1)/25).
        cutoff = (8 * (st.last_metric // self.hop + 1) - 1) // 25 + 1
        block_bytes = 2 * self.chunk_samples
        while st.pending:
            start, pcm = st.pending[0]
            if start >= cutoff:
                return
            pos = start
            limit = min(cutoff, start + len(pcm)//2)
            while pos < limit:
                # The first PCM index at or after a PFB edge is ceil(8*tick/25).
                while st.edges:
                    frame, active = st.edges[0]
                    edge = (8 * (frame // self.hop) + 24) // 25
                    if edge > pos:
                        break
                    st.edges.popleft()
                    if active != st.active:
                        self.flush(ch, st)
                        st.active = active
                else:
                    edge = limit
                if not st.block:
                    st.block_start = pos
                end = min(limit, edge, pos + (block_bytes-len(st.block))//2)
                st.block.extend(pcm[2*(pos-start):2*(end-start)])
                pos = end
                if len(st.block) == block_bytes:
                    self.flush(ch, st)
            st.pending_samples -= pos-start
            if pos == start + len(pcm)//2:
                st.pending.popleft()
            else:
                st.pending[0] = (pos, pcm[2*(pos-start):])
