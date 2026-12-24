"""Hit a pad and it lights up; harder hits are brighter. The strip follows your finger."""
from og_mk3 import MK3, STRIP_RANGE, led_value

with MK3() as mk3:
    try:
        for event in mk3.events():
            if event.kind == "pad" and event.action == "hit":
                mk3.set_pad(event.target, "cyan", bright=event.value > 1500)
            elif event.kind == "pad" and event.action == "release":
                mk3.set_pad(event.target, None)
            elif event.kind == "strip" and event.target == 1:
                lit = round(event.value / STRIP_RANGE * 25)
                mk3.strip_leds = [led_value("magenta") if i < lit else 0 for i in range(25)]
            else:
                continue
            mk3.show()
    except KeyboardInterrupt:
        pass
