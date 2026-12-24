# Contributing

Bug reports, fixes and new ideas are welcome. You don't need an MK3 or Ableton Live for most
of it: the tests run without either.

## Set up

Python 3.12 or 3.13, on macOS or Windows.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tests/run_all.py
```

On Windows the folder is `.venv\Scripts`, and `app\requirements-windows.txt` is needed too.

## Making a change

- For anything bigger than a fix, open an issue first, so nobody does work that can't go in.
- Add or change a test in `tests/`. Each `test_*.py` is a plain script that prints `PASS` or
  `FAIL` for each check.
- Run every test before opening the pull request, and say in it whether you tried the change
  on a real MK3. "No" is fine; it just tells us what's left to check.
- If it changes what someone sees or does, update `README.md` and `CHANGELOG.md`.

The driver in `driver/` is a package of its own, which other projects use: keep the app out of
it, and mind that renaming something there breaks their code. Its tests are in `driver/tests`.

How the files fit together is under "How it works" in the README, and the hardware is
described in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Especially useful

- **Raw recordings from other MK3s.** `python -m og_mk3 --raw` prints the reports. Firmware
  differences, and the bits nobody has identified yet, are hard to find with one device.
- **Linux.** The app isn't built for it. The driver ([og-mk3](driver)) uses only portable
  libraries, and its tests run there, but it hasn't been tried with an MK3.

Contributions are under the project's [MIT license](LICENSE).

## Releasing og-mk3

1. Set `__version__` in `driver/src/og_mk3/__init__.py`. For the first release, also change the
   install section of `driver/README.md` to `pip install og-mk3`.
2. Push a tag to match, such as `og-mk3-v0.1.0`. `publish-og-mk3.yml` tests it and puts it on
   PyPI, which has to have that workflow and its `pypi` environment set as a trusted publisher.
