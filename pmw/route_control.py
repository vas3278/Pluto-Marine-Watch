"""Bench runtime route table transport for the stopped kernel DMA adapter.

RF/LO control, hardware approval and live activation are deliberately out of scope.
"""
from .plan_builder import ROUTE_CONTROL_ABI, STANDARD_CAPACITIES, STANDARD_CHANNELS

def payload(config):
    capacity=config.get("hardware_channels")
    if (config.get("profile")!="standard" or
            config.get("route_control_abi")!=ROUTE_CONTROL_ABI or config.get("fft_size")!=512
            or type(capacity) is not int or capacity not in STANDARD_CAPACITIES
            or config.get("hardware_iq_channels")!=capacity):
        raise ValueError("unsupported route-control profile")
    routes=config["routes"]
    if not 1<=len(routes)<=capacity or len(routes)!=config["channels"]:
        raise ValueError("invalid route count")
    words=[]
    previous=-1
    for idx,route in enumerate(routes):
        bin_id=route["fft_bin"]
        kind=route["kind"]
        if (route["route_id"]!=idx or type(bin_id) is not int
                or not previous<bin_id<512 or kind not in ("voice","digital")):
            raise ValueError("invalid dense runtime route mapping")
        words.append(bin_id | ((kind=="digital")<<9))
        previous=bin_id
    return (" ".join(map(str,words))+"\n").encode("ascii")

def verify_device_capacity(control, expected):
    try:
        value=control.with_name("route_capacity").read_text(encoding="ascii")
    except FileNotFoundError:
        if expected==STANDARD_CHANNELS:
            return  # Existing Standard 36 kernel ABI.
        raise ValueError("device does not report Standard route capacity") from None
    if value.strip() not in {str(n) for n in STANDARD_CAPACITIES}:
        raise ValueError("invalid device route capacity")
    if int(value)!=expected:
        raise ValueError("device route capacity does not match configured Standard capacity")


def stage(control,config):
    """One bounded sysfs write. The kernel verifies the full committed table."""
    data=payload(config)
    with control.open("wb",buffering=0) as tx:
        if tx.write(data)!=len(data):
            raise OSError("short route-control write")
