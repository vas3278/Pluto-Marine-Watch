"""Bounded, pure preparation of a Standard request; never tunes or saves it."""
import json
from .plan_builder import CONFIG, STANDARD_CHANNELS, build, check_standard_capacity, expand, factory_request

MAX_PREVIEW_BYTES=16*1024

def catalog(*,standard_capacity=STANDARD_CHANNELS):
    full=json.loads((CONFIG/"marine_default.json").read_text(encoding="utf-8"))
    ranks={c["frequency_hz"]:c["priority"] for c in factory_request(standard_capacity=standard_capacity)["channels"]}
    return dict(status=full["status"],source=full["source"],standard_limit=standard_capacity,
                channels=[dict(c,factory_priority=ranks.get(c["frequency_hz"])) for c in full["channels"]])

def _keys(value,allowed,required=()):
    if not isinstance(value,dict) or value.keys()-allowed or not set(required)<=value.keys():
        raise ValueError("unexpected or missing plan field")

def _label(value):
    if not isinstance(value,str) or not value.strip() or len(value)>64 or any(ord(c)<32 for c in value):
        raise ValueError("invalid channel label")

def prepare(request, *, standard_capacity=STANDARD_CHANNELS):
    check_standard_capacity("standard",standard_capacity)
    _keys(request,{"channels","grids","lo_hz","allow_extended_tuning"})
    allow=request.get("allow_extended_tuning",False)
    if type(allow) is not bool:
        raise ValueError("allow_extended_tuning must be an explicit boolean")
    channels=request.get("channels",[])
    grids=request.get("grids",[])
    if not isinstance(channels,list) or not isinstance(grids,list):
        raise ValueError("channels and grids must be arrays")
    if len(channels)>standard_capacity or len(grids)>standard_capacity:
        raise ValueError(f"Standard supports at most {standard_capacity} active physical frequencies")
    priorities=set()
    for c in channels:
        _keys(c,{"frequency_hz","mode","channel","priority"},{"frequency_hz","mode"})
        if "channel" in c:_label(c["channel"])
        if not isinstance(c["mode"],str):raise ValueError("invalid mode")
        if "priority" in c:
            rank=c["priority"]
            if type(rank) is not int or not 1<=rank<=standard_capacity or rank in priorities:
                raise ValueError("invalid or duplicate priority")
            priorities.add(rank)
    total=len(channels)
    for grid in grids:
        _keys(grid,{"start_hz","step_hz","count","prefix","mode"},{"start_hz","step_hz","count"})
        if "prefix" in grid:_label(grid["prefix"])
        if not isinstance(grid.get("mode","NFM"),str):raise ValueError("invalid mode")
        if type(grid["count"]) is not int or grid["count"]<1:
            raise ValueError("invalid grid count")
        total+=grid["count"]
    if not 1<=total<=standard_capacity:
        raise ValueError(f"Standard supports 1..{standard_capacity} active physical frequencies")
    if "lo_hz" in request and type(request["lo_hz"]) is not int:
        raise ValueError("invalid LO")
    ranked=expand(dict(channels=channels,grids=grids))
    for channel in ranked:_label(channel["channel"])
    # Explicit unique ranks precede unranked entries; ties are rejected above.
    # Sort is stable, so entry order supplies the unranked priority. DMA IDs are separate.
    ranked.sort(key=lambda channel:channel.get("priority",standard_capacity+1))
    clean=dict(channels=[dict(channel=c["channel"],frequency_hz=c["frequency_hz"],mode=c["mode"],
                              priority=i+1) for i,c in enumerate(ranked)])
    if "lo_hz" in request:clean["lo_hz"]=request["lo_hz"]
    preview=build(clean,allow_extended_tuning=allow,standard_capacity=standard_capacity)
    # Export the exact chosen LO so a later restart cannot silently recalculate it.
    clean["lo_hz"]=preview["lo_hz"]
    return dict(draft_request=clean,preview=preview,active_changed=False,
                restart_required=True,requires_extended_tuning_opt_in=preview["extended_tuning_required"])
