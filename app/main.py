"""Flask API по контракту docs/API.md. Запуск: python -m app.main → http://127.0.0.1:5000"""
from dataclasses import asdict

from flask import Flask, jsonify, request

from . import pipeline, storage
from .extractors import EXTRACTORS
from .schema import FIELDS
from .validate import validate


def create_app() -> Flask:
    app = Flask(__name__)

    @app.get("/api/schema")
    def schema():
        return jsonify([asdict(f) for f in FIELDS])

    @app.post("/api/extract")
    def extract():
        body = request.get_json(silent=True) or {}
        messages = body.get("messages")
        extractor = body.get("extractor", "baseline")
        if not isinstance(messages, list) or not messages:
            return jsonify(error="messages: непустой список обязателен"), 400
        if extractor not in EXTRACTORS:
            return jsonify(error=f"неизвестный extractor: {extractor}"), 400
        try:
            return jsonify(pipeline.run(messages, extractor))
        except NotImplementedError as e:
            return jsonify(error=str(e)), 501

    @app.post("/api/applications")
    def create():
        body = request.get_json(silent=True) or {}
        if not isinstance(body.get("messages"), list):
            return jsonify(error="messages обязателен"), 400
        return jsonify(storage.create(body["messages"], body.get("fields", {}))), 201

    @app.get("/api/applications")
    def list_apps():
        return jsonify(storage.list_all())

    @app.get("/api/applications/<int:app_id>")
    def get_app(app_id):
        a = storage.get(app_id)
        return (jsonify(a), 200) if a else (jsonify(error="не найдено"), 404)

    @app.post("/api/applications/<int:app_id>/submit")
    def submit(app_id):
        """Отправку в скоринг подтверждает только человек: confirmed_by обязателен."""
        a = storage.get(app_id)
        if not a:
            return jsonify(error="не найдено"), 404
        body = request.get_json(silent=True) or {}
        if not body.get("confirmed_by"):
            return jsonify(error="confirmed_by обязателен: заявку подтверждает менеджер"), 400
        raw = body.get("fields", {k: v["value"] if isinstance(v, dict) else v for k, v in a["fields"].items()})
        norm, errors, missing = validate(raw)
        if errors or missing:
            return jsonify(error="анкета не готова", errors=errors, missing=missing), 422
        return jsonify(storage.submit(app_id, norm, body["confirmed_by"]))

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
