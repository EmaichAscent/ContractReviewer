"""Admin-only screens whose features arrive in later stories. They exist now so
the role table covers them from day one (CLI-US-004 AC2/AC3)."""
from flask import Blueprint, render_template

from ..access import ADMIN, access

bp = Blueprint("admin_stubs", __name__)


@bp.get("/admin/suggestions")
@access(ADMIN)
def suggestions():
    return render_template("stub.html", title="Suggested fee types",
                           message="Suggested fee types will be resolved here in a later release.")
