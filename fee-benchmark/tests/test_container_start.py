"""The container starts as root only to fix the storage volume's ownership, then drops privileges."""
import os
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_start_script_chowns_storage_then_drops_to_non_root_before_gunicorn():
    sh = (ROOT / "start.sh").read_text()
    assert os.stat(ROOT / "start.sh").st_mode & stat.S_IXUSR
    chown = sh.index('chown -R "$APP_UID:$APP_UID" "$STORAGE_DIR"')
    drop = sh.index("exec setpriv --reuid=")
    assert chown < drop < sh.index("gunicorn", drop)
    assert "APP_UID=10001" in sh


def test_dockerfile_uses_start_script_and_user_is_created():
    d = (ROOT / "Dockerfile").read_text()
    assert 'CMD ["/app/start.sh"]' in d and "useradd --create-home --uid 10001 app" in d
    assert "start.sh" in d.split("COPY manage.py")[1].splitlines()[0]
