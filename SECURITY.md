# Security

Please report a vulnerability privately, with **Report a vulnerability** under this
repository's Security tab, and not in a public issue. Only the latest release gets fixes.

Worth knowing when you look:

- The bridge talks to Ableton Live over OSC on UDP 11000 and 11001, with no password. The
  bundled AbletonOSC is patched to listen on 127.0.0.1 only; upstream listens on every
  network interface.
- With "Dance to Music", "Sample the Mac" and "Key Lock", the app hears the computer's sound
  output.
- The builds aren't signed by an identified developer.
