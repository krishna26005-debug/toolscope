"""Apply schema migrations to the configured database (TOOLSCOPE_DB_URL). See toolscope.storage.migrate."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sqlalchemy import create_engine  # noqa: E402

from toolscope.storage import migrate  # noqa: E402
from toolscope.utils.config import get_settings  # noqa: E402

cmds = {"upgrade", "stamp-existing", "current"}
if len(sys.argv) != 2 or sys.argv[1] not in cmds:
    sys.exit(f"usage: python scripts/migrate.py {{{'|'.join(sorted(cmds))}}}")
url = get_settings().toolscope_db_url
if sys.argv[1] == "upgrade":
    migrate.upgrade(url)
    print("upgraded to", migrate.current_revision(create_engine(url)))
elif sys.argv[1] == "stamp-existing":
    migrate.stamp(url, "0001")
    print("stamped as 0001 (tables already existed; nothing was changed)")
else:
    print("current revision:", migrate.current_revision(create_engine(url)))
