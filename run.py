"""Start the Health Alerts dashboard: python run.py, then open http://localhost:5050"""
import os

from dotenv import load_dotenv

load_dotenv()

from healthalerts.app import app  # noqa: E402

if __name__ == "__main__":
    # HOST=0.0.0.0 python run.py lets other computers on the same Wi-Fi open it (two nurses, two laptops).
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=5050, debug=False, threaded=True)
