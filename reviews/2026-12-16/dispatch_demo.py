"""Local rule-based dispatch example. No external services or operations.

python dispatch_demo.py --decision accept
python dispatch_demo.py --decision reject --takeover R3
python dispatch_demo.py --value 5200 --decision accept
"""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Rider:
    id: str
    zones: tuple
    stops: int
    capacity: int

    def eligible(self, zone):
        return zone in self.zones and self.stops < self.capacity


def simulate(decision="accept", value=800, takeover="R3"):
    if value < 0 or decision not in {"accept", "reject"}:
        raise ValueError("invalid order value or confirmation")
    riders = {r.id:r for r in (Rider("R1",("A",),0,2), Rider("R2",("B",),0,2), Rider("R3",("A","B"),2,3))}
    records = []
    order = {"id":"D01", "zone":"A", "value":value, "rider":None, "revision":0}

    def record(action, owner, **detail):
        records.append({"seq":len(records)+1,"action":action,"owner":owner,
                        "order":dict(order),"loads":{k:r.stops for k,r in riders.items()},**detail})

    def candidates():
        return [r.id for r in sorted(riders.values(),key=lambda r:(r.stops,r.id)) if r.eligible(order["zone"])]

    def assign(rid, owner):
        if order["rider"] is not None or rid not in candidates():
            raise ValueError("assignment conflicts with order state, area or capacity")
        riders[rid].stops += 1
        order.update(rider=rid,revision=order["revision"]+1)
        record("assigned",owner)

    def review(options, reason):
        record("confirmation_requested","agent",candidates=options,reason=reason)
        if options and decision=="accept":
            record("confirmed","dispatcher",choice=options[0])
            assign(options[0],"dispatcher")
        else:
            record("takeover","dispatcher",reason="rejected" if options else "no_candidate")
            if takeover not in options:
                record("held","dispatcher",reason="selected_rider_unavailable")
                return
            assign(takeover,"dispatcher")

    record("trigger","system")
    first = candidates()
    if value>=5000:
        review(first,"high_value")
    else:
        record("ranked","agent",candidates=first)
        assign(first[0],"agent")
    if order["rider"] is None:
        return records
    previous=order["rider"]
    order["zone"]="B"
    record("address_changed","customer",previous_zone="A")
    # The delivery address changes after the first assignment. Replan on this event.
    riders[previous].stops -= 1
    order.update(rider=None,revision=order["revision"]+1)
    record("assignment_revoked","system",previous_rider=previous)
    review(candidates(),"address_change")
    if order["rider"] is not None:
        record("closed","system")
    return records


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--decision",choices=["accept","reject"],default="accept")
    parser.add_argument("--takeover",default="R3")
    parser.add_argument("--value",type=int,default=800)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    data=json.dumps(simulate(args.decision,args.value,args.takeover),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(data,encoding="utf8")
    else:
        print(data)
