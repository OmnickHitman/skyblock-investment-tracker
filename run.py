"""Start the app:  python run.py

`python run.py --selftest` opens the main window off-screen with a throwaway data folder and exits
with code 0 if everything loads (used by the release build to catch missing files)."""
import os
import sys
import tempfile

if __name__ == "__main__":
    if "--selftest" in sys.argv:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ["SKYBLOCK_TRACKER_DATA"] = tempfile.mkdtemp()
        from sbtracker.app import selftest
        sys.exit(selftest())
    from sbtracker.app import main
    main()
