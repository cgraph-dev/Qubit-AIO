"""Owner-scoped stdio transport for the private Office bridge."""

import json
import os
from pathlib import Path
import re
import sys
import uuid

from ..office_bridge import PREFIX, dispatch_profile
from .city_project import Profile, require

if __name__ == "__main__":
    os.umask(0o077)
    try:
        home = Path.home()
        require(
            home == Path.cwd()
            and home.name == str(uuid.UUID(home.name))
            and home.parent.name == "mansion"
            and home.stat().st_uid == os.getuid()
            and not home.stat().st_mode & 0o077
            and not any(p.is_symlink() for p in home.rglob("*")),
            "unsafe_home",
        )
        status, data = dispatch_profile(
            Profile(home),
            home.name,
            path=PREFIX + "city-project",
            query="",
            method="POST",
            body={**json.load(sys.stdin), "version": 1},
        )
        print(json.dumps(data if status == 200 else {"errorCode": "access"}))
    except BlockingIOError:
        print(json.dumps({"errorCode": "busy"}))
    except Exception as exc:
        code = (
            str(exc)
            if type(exc) is ValueError and re.fullmatch("[a-z_]+", str(exc))
            else getattr(exc, "code", "invalid")
        )
        print(json.dumps({"errorCode": code}))
