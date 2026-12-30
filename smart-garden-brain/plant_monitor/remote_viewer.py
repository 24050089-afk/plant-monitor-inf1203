"""Read-only mobile viewer served separately from the control dashboard."""

import hashlib
import hmac

from flask import Flask, Response, jsonify, request


def create_remote_app(token, status_provider, camera_provider, history_view=None):
    if not isinstance(token, str) or len(token) < 32:
        raise ValueError("PLANT_LAN_TOKEN cần ít nhất 32 ký tự")
    app = Flask("plant_remote_viewer")

    @app.before_request
    def authorize_api():
        if request.path.startswith("/api/"):
            supplied = request.headers.get("Authorization", "")
            expected = "Bearer " + token
            if not hmac.compare_digest(supplied, expected):
                return jsonify({"error": "Cần mã truy cập xem từ xa"}), 401

    @app.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    if history_view:
        app.add_url_rule("/api/history", view_func=history_view)

    @app.get("/api/status")
    def status():
        return jsonify(status_provider())

    @app.get("/api/camera")
    def camera():
        image = camera_provider()
        if not image:
            return Response(status=503)
        tag = hashlib.blake2s(image, digest_size=16).hexdigest()
        response = (Response(status=304) if request.if_none_match.contains(tag)
                    else Response(image, mimetype="image/jpeg"))
        response.set_etag(tag)
        return response

    return app
