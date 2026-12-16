"""Entry point for the Windows executable."""

import multiprocessing

from estimator.app import main

if __name__ == "__main__":
    # The Monte Carlo workers start as copies of this program: a copy runs its work, not the application.
    multiprocessing.freeze_support()
    raise SystemExit(main())
