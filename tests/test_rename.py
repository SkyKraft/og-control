"""The app's data and Start at Login carry over from its old names."""
import os
import sys
import tempfile
from pathlib import Path

from helpers import check, finish

import mk3_platform

with tempfile.TemporaryDirectory() as folder:
    support = Path(folder) / mk3_platform.APP_NAME
    check("nothing to take over: nothing happens", (mk3_platform.adopt_old_data(support), support.exists()), (None, False))
    newest, oldest = (support.with_name(name) for name in mk3_platform.OLD_NAMES)
    for old in (newest, oldest):
        (old / "samples").mkdir(parents=True)
        (old / "settings.json").write_text(old.name)
    support.mkdir()  # as macOS does, before the app gets to look
    check("the newest old folder is taken over", mk3_platform.adopt_old_data(support), newest)
    check("with its settings and samples", ((support / "settings.json").read_text(), (support / "samples").is_dir()),
          (newest.name, True))
    check("and only once", (mk3_platform.adopt_old_data(support), oldest.exists()), (None, True))

try:
    import mk3_app
except ImportError:
    mk3_app = None  # not on a Mac, or without the app's packages
if mk3_app:
    with tempfile.TemporaryDirectory() as folder:
        agent = Path(folder) / "agent.plist"
        new = Path("/Applications/OG Control.app")
        mk3_app.update_login_agent(new, agent)
        check("Start at Login stays off if it was off", agent.exists(), False)
        for name in mk3_platform.OLD_NAMES:
            mk3_app.write_login_agent(Path(f"/Applications/{name}.app"), agent)
            before = agent.read_text()
            mk3_app.update_login_agent(Path("/Volumes/OG Control 1.3.0/OG Control.app"), agent)
            check(f"{name}: left alone when run from the disk image", agent.read_text(), before)
            mk3_app.update_login_agent(new, agent)
            check(f"{name}: at login, the new app opens", (f"<string>{new}</string>" in agent.read_text(),
                                                            name in agent.read_text()), (True, False))

if sys.platform == "win32" and os.environ.get("CI"):  # it changes the registry: not on anyone's own computer
    import winreg

    import mk3_win32
    mk3_win32.update_start_at_login()
    check("Start at Login stays off if it was off", mk3_win32.starts_at_login(), False)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, mk3_win32.RUN_KEY) as key:
        winreg.SetValueEx(key, mk3_platform.OLD_NAMES[0], 0, winreg.REG_SZ, "old.exe")
    mk3_win32.update_start_at_login()
    check("on under the old name: on under the new one", mk3_win32.starts_at_login(), True)
    mk3_win32.set_start_at_login(False)

finish()
