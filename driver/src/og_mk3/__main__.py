"""See what the MK3 sends, and light the pads you hit: python -m og_mk3"""
import argparse
import sys

from . import COLORS, PID, VID, connect

# hidraw is the pads, knobs and lights; usb is the screens. "uaccess" lets whoever is logged in
# at the computer use them, and only works from a file that sorts before 73.
UDEV_RULE = f"""# Maschine MK3, for og-mk3
KERNEL=="hidraw*", ATTRS{{idVendor}}=="{VID:04x}", ATTRS{{idProduct}}=="{PID:04x}", TAG+="uaccess"
SUBSYSTEM=="usb", ATTR{{idVendor}}=="{VID:04x}", ATTR{{idProduct}}=="{PID:04x}", TAG+="uaccess"
"""


def main():
    parser = argparse.ArgumentParser(prog="python -m og_mk3", description="Read the MK3 and light the pads you hit.")
    parser.add_argument("--raw", action="store_true",
                        help="also print each raw report that differs from the previous one")
    parser.add_argument("--pressure", action="store_true",
                        help="also print pad pressure (aftertouch) updates while pads are held")
    parser.add_argument("--udev-rule", action="store_true",
                        help="print the rule that lets you use the MK3 on Linux without being root, and stop")
    args = parser.parse_args()
    if args.udev_rule:
        print(UDEV_RULE, end="")
        return
    try:
        mk3 = connect()
    except OSError as e:
        sys.exit(str(e))
    print("Connected. Hit pads, press buttons, turn knobs. Ctrl+C to quit.")
    last_raw = {}
    try:
        mk3.sweep()
        while True:
            events = mk3.poll()
            report = mk3.last_report
            if args.raw and report and last_raw.get(report[0]) != report:
                print("raw", bytes(report).hex(" "))
                last_raw[report[0]] = report
            for ev in events:
                if ev.action != "pressure" or args.pressure:
                    print(f"{ev.kind:8} {ev.target!s:15} {ev.action:13} {ev.value or ''}")
                if ev.kind == "pad" and ev.action in ("hit", "release"):
                    mk3.set_pad(ev.target, COLORS[ev.target] if ev.action == "hit" else None)
                    mk3.show()
    except KeyboardInterrupt:
        print()
    except OSError:
        sys.exit("The MK3 was unplugged.")
    finally:
        mk3.close()


if __name__ == "__main__":
    main()
