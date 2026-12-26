#!/usr/bin/env python3
"""Serve the built Vue application and the same-origin API, not the project tree."""
from __future__ import annotations

import os
import re
from pathlib import Path

from flask import Flask, abort, redirect, send_file

from api_server import app, run_server
from web_support import ProjectFiles, UnsafePath


def normalize_base_path(value: str) -> str:
    if value == "/":
        return "/"
    if not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+/?", value):
        raise ValueError("OMS_BASE_PATH must be an absolute application path")
    return value.rstrip("/") + "/"


def register_static_routes(application: Flask, base_path: str | None = None) -> None:
    files: ProjectFiles = application.extensions["oms_files"]
    base = normalize_base_path(base_path if base_path is not None else os.environ.get("OMS_BASE_PATH", "/"))
    application.config["OMS_BASE_PATH"] = base

    @application.get("/", defaults={"path": ""})
    @application.get("/<path:path>")
    def serve_application(path: str):
        if path == "diagnosis_viewer.html" or not path:
            return redirect(base + "overview", code=302)
        if base != "/":
            if path == base.strip("/"):
                return redirect(base + "overview", code=302)
            prefix = base.lstrip("/")
            if not path.startswith(prefix):
                abort(404)
            path = path[len(prefix):]
        if path in ("", "diagnosis_viewer.html"):
            return redirect(base + "overview", code=302)
        if path.startswith("api/") or path.startswith("experiments/"):
            abort(404)
        is_page = path in ("overview", "diagnosis", "events", "settings") or bool(
            re.fullmatch(r"diagnosis/[A-Za-z0-9_-]+", path)
        )
        if is_page:
            relative = "dist/index.html"
        elif path.startswith("assets/") and Path(path).suffix.lower() in {
            ".js", ".css", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".woff", ".woff2", ".ttf"
        }:
            relative = "dist/" + path
        elif path in ("favicon.ico", "favicon.svg", "robots.txt"):
            relative = "dist/" + path
        else:
            abort(404)
        try:
            target = files.path(relative)
        except UnsafePath:
            abort(403)
        if not target.is_file():
            abort(404)
        response = send_file(target, conditional=True)
        if is_page:
            response.headers["Cache-Control"] = "no-cache"
        return response


register_static_routes(app)


if __name__ == "__main__":
    run_server(app, default_port=3000)
