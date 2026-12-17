import pickle
import threading
from datetime import datetime

import numpy as np
from sklearn.metrics import silhouette_score
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from climate import climate_bp
from data_gen import generate_batch, random_batch_size

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "meteo.db"
MODEL_PATH = BASE_DIR / "model.pkl"

app = Flask(__name__)
app.register_blueprint(climate_bp, url_prefix="/api")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def add_new_batch(n=None):
    """Генерация и запись в таблицу history новых показаний метеостанции.
    Студент может вызвать её из /api/train, чтобы сымитировать работу станции.
    Возвращает список добавленных строк (Temperature, Humidity).
    """
    if n is None:
        n = random_batch_size()
    rows = generate_batch(n)
    conn = get_db()
    cur = conn.cursor()
    cur.executemany(
        "INSERT INTO history (Temperature, Humidity) VALUES (?, ?)", rows
    )
    conn.commit()
    conn.close()
    return rows


# Один запрос обучения за раз: версии не конфликтуют.
train_lock = threading.Lock()


@app.post("/api/train")
def train():
    with train_lock:
        conn = get_db()
        version = 1
        original = None
        replaced = False
        temp = MODEL_PATH.with_suffix(".tmp")
        timestamp = datetime.now().isoformat(sep=" ", timespec="seconds")
        try:
            last = conn.execute("SELECT MAX(CAST(model_version AS INTEGER)) FROM training_logs").fetchone()[0]
            version = int(last or 1) + 1
            original = MODEL_PATH.read_bytes()
            payload = pickle.loads(original)
            model = payload["model"]
            version = max(version, int(payload["version"]) + 1)
            # Новая порция записывается в SQLite и читается обратно.
            rows = generate_batch(random_batch_size())
            first = conn.execute("SELECT COALESCE(MAX(id), 0) FROM history").fetchone()[0]
            conn.executemany("INSERT INTO history (Temperature, Humidity) VALUES (?, ?)", rows)
            batch = np.array([tuple(r) for r in conn.execute(
                "SELECT Temperature, Humidity FROM history WHERE id > ? ORDER BY id", (first,))], dtype=float)
            # partial_fit продолжает обучение существующих центров и счетчиков.
            model.partial_fit(batch)
            history = np.array([tuple(r) for r in conn.execute(
                "SELECT Temperature, Humidity FROM history ORDER BY id")], dtype=float)
            labels = model.predict(history)
            inertia = float(-model.score(history))
            silhouette = float(silhouette_score(history, labels)) if 1 < len(set(labels)) < len(history) else None
            payload.update(model=model, version=version)
            temp.write_bytes(pickle.dumps(payload))
            conn.execute("INSERT INTO training_logs (timestamp, model_version, status, inertia, silhouette) VALUES (?, ?, ?, ?, ?)",
                         (timestamp, str(version), "success", inertia, silhouette))
            temp.replace(MODEL_PATH)
            replaced = True
            conn.commit()
            return jsonify(status="success", model_version=version, inertia=inertia,
                           silhouette=silhouette, batch_size=len(batch))
        except Exception as exc:
            conn.rollback()
            if replaced:
                MODEL_PATH.write_bytes(original)
            app.logger.exception("Training failed")
            try:
                conn.execute("INSERT INTO training_logs (timestamp, model_version, status) VALUES (?, ?, ?)",
                             (timestamp, str(version), "error"))
                conn.commit()
            except sqlite3.Error:
                app.logger.exception("Cannot write training log")
            return jsonify(status="error", error=str(exc)), 500
        finally:
            temp.unlink(missing_ok=True)
            conn.close()


@app.get("/api/training_logs")
def training_logs():
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM training_logs ORDER BY id DESC LIMIT 20").fetchall()
        return jsonify([dict(row) for row in rows])
    finally:
        conn.close()


@app.route("/")
def index():
    return render_template("index.html")

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
