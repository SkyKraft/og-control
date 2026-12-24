"""Send everything the MK3 does over OSC, for TouchDesigner, Max, Resolume, SuperCollider and so on.

Needs python-osc (pip install python-osc).

    python osc.py                      # to port 9000 on this computer
    python osc.py 192.168.1.20 7000    # to another one

Addresses are /mk3/<kind>/<target>/<action> with one number, such as /mk3/pad/0/hit 2100
or /mk3/knob/3/turn -12. The numbers are in the README's table of events.
"""
import sys

from og_mk3 import MK3


def osc_message(event):
    return f"/mk3/{event.kind}/{event.target}/{event.action}", event.value


def main():
    from pythonosc.udp_client import SimpleUDPClient

    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 9000
    client = SimpleUDPClient(host, port)
    with MK3() as mk3:
        try:
            for event in mk3.events():
                client.send_message(*osc_message(event))
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
