"""Start Health Alerts: python run.py

Two addresses, one tool (same rules, same data):
  http://localhost:5050  the nurse dashboard
  http://localhost:5051  the patient side (check-ins come in here)
HOST=0.0.0.0 python run.py lets other computers on the same Wi-Fi open them.
"""
import os
import threading

from dotenv import load_dotenv

load_dotenv()

from werkzeug.serving import make_server  # noqa: E402

from healthalerts.app import NURSE_PORT, PATIENT_PORT, app  # noqa: E402

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    nurse = make_server(host, NURSE_PORT, app, threaded=True)
    patient = make_server(host, PATIENT_PORT, app, threaded=True)
    threading.Thread(target=patient.serve_forever, daemon=True).start()
    print(f"Nurse dashboard: http://localhost:{NURSE_PORT}\nPatient side:    http://localhost:{PATIENT_PORT}", flush=True)
    nurse.serve_forever()
