"""Start the Health Alerts dashboard: python run.py, then open http://localhost:5050"""
from dotenv import load_dotenv

load_dotenv()

from healthalerts.app import app  # noqa: E402

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, debug=False)
