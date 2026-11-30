"""I open the packaged LocalMind application."""
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    if "--smoke-test" in sys.argv:
        import tempfile
        from PySide6.QtWidgets import QApplication
        from localmind.ui import MainWindow
        app = QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder) / "smoke.sqlite3")
            window.show()
            app.processEvents()
            assert window.tabs.count() == 3
            window.close()
        sys.exit(0)
    if "--check-local-ai" in sys.argv:
        import json
        result = {"ready": False, "error": None}
        from localmind.services import ClassifierGateway
        try:
            from localmind.runtime import ensure_local_helper
            ensure_local_helper()
            result["model"] = ClassifierGateway().warm()
            result["ready"] = True
        except Exception as exc:
            result["error"] = str(exc)
        target = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "localmind" / "exe-startup-check.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2), encoding="utf-8")
        sys.exit(0 if result["ready"] else 1)
    from localmind.ui import main
    main()
