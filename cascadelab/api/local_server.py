"""Petit serveur local pour la carte : `cascadelab map`.

Il ne sert que deux dossiers, en lecture seule, et seulement sur cette machine
(127.0.0.1) :

- `/map/`             la page de la carte (dossier `map/` du dépôt) ;
- `/data/processed/`  les fichiers produits par `cascadelab fetch`.

Rien d'autre n'est accessible (ni `data/raw/`, ni le code, ni la liste des
fichiers d'un dossier). Règle du projet : la carte des sites reste locale.
"""

from __future__ import annotations

import posixpath
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from cascadelab.core.config import ROOT


def default_routes(data_dir: Path) -> dict[str, Path]:
    """Préfixe d'URL → dossier servi."""
    return {"/map/": ROOT / "map", "/data/processed/": data_dir / "processed"}


def resolve_route(url_path: str, routes: dict[str, Path]) -> Path | None:
    """Fichier à servir pour un chemin d'URL, ou None s'il est hors des dossiers autorisés."""
    path = unquote(urlsplit(url_path).path)
    if "\x00" in path or "\\" in path:
        return None
    path = posixpath.normpath(path)
    for prefix, root in routes.items():
        if path.startswith(prefix) or path + "/" == prefix:
            rel = path[len(prefix) :].lstrip("/")
            root = root.resolve()
            target = (root / rel).resolve()
            if target == root or root in target.parents:
                return target
    return None


class _Handler(SimpleHTTPRequestHandler):
    routes: dict[str, Path] = {}

    def do_GET(self) -> None:
        if urlsplit(self.path).path in ("", "/"):
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "/map/")
            self.end_headers()
            return
        target = resolve_route(self.path, self.routes)
        if target is None or not target.exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if target.is_dir() and not (target / "index.html").exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        super().do_GET()

    def do_HEAD(self) -> None:
        self.send_error(HTTPStatus.METHOD_NOT_ALLOWED)

    def translate_path(self, path: str) -> str:
        target = resolve_route(path, self.routes)
        return str(target) if target is not None else "/nonexistent"

    def list_directory(self, path):  # type: ignore[no-untyped-def]
        self.send_error(HTTPStatus.NOT_FOUND)
        return None

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass  # silencieux : la commande affiche déjà l'adresse


# Types servis correctement même si le système ne les connaît pas (Windows).
_Handler.extensions_map = {
    **SimpleHTTPRequestHandler.extensions_map,
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".geojson": "application/geo+json",
    ".json": "application/json",
}


def make_server(routes: dict[str, Path], port: int = 8000) -> ThreadingHTTPServer:
    """Serveur limité aux `routes`, joignable seulement depuis cette machine."""
    handler = type("CarteHandler", (_Handler,), {"routes": routes})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)
