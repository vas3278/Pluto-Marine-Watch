"""Conflict-free four-bank mapping for two consecutive radix-2 butterflies."""
def bank(address):
    # XOR alternating address bits into two parity bits.
    # This alone is not sufficient for every pair of consecutive butterflies.
    return ((address & 0x55555555).bit_count() & 1) | (((address & 0xaaaaaaaa).bit_count() & 1)<<1)

def stage_bank(address, stage):
    # One bit distinguishes butterfly endpoints, the other distinguishes lanes.
    lane_bit=1 if stage==0 else 0
    return ((address>>stage)&1) | (((address>>lane_bit)&1)<<1)

def stage_row(address,stage,width):
    lane_bit=1 if stage==0 else 0
    bits=[b for b in range(width) if b not in (stage,lane_bit)]
    return sum(((address>>b)&1)<<i for i,b in enumerate(bits))

def addresses(n,stage,k):
    h=1<<stage
    a=(k//h)*2*h+k%h
    return a,a+h
