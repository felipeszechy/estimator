import os
import tempfile

# Automatic copies of test projects go to a scratch folder, not the user's app data.
os.environ.setdefault("ESTIMATOR_BACKUPS", tempfile.mkdtemp(prefix="estimator-backups-"))
