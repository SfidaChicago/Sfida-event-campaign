import os
import tempfile

# Set before app.py is imported anywhere: a throwaway outreach database and no background scheduler.
os.environ.setdefault("OUTREACH_DB", os.path.join(tempfile.mkdtemp(), "outreach.db"))
os.environ["OUTREACH_SCHEDULER"] = "0"
os.environ.setdefault("ADMIN_KEY", "secret")
