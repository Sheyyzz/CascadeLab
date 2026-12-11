"""Petit serveur local pour la carte : `cascadelab map`.

Il ne sert que deux dossiers, en lecture seule, et seulement sur cette machine
(127.0.0.1) :

- `/map/`             la page de la carte (dossier `map/` du dépôt) ;
- `/data/processed/`  les fichiers produits par `cascadelab fetch`.

Deux écritures, acceptées seulement depuis la carte elle-même (en-têtes Host et
Origin de cette machine, corps JSON) : une autre page web ne peut pas les déclencher.

- `POST /api/simulate` (bouton « Lancer » de l'onglet Scénario) lance le moteur sur
  la ville et la zone servies et réécrit simulation.json ;
- `POST /api/briefing` (bouton « Rédiger » de la zone Briefing) fait écrire le
  résumé par le LLM local et réécrit briefing.json ;
- `POST /api/communes`, `/api/ville`, `/api/ville/etat` (onglet « Ville » du panneau de gauche) :
  cherche une commune suisse, la prépare (fetch, liens, build) et suit l'avancement
  (voir api/villes.py).

Rien d'autre n'est accessible (ni `data/raw/`, ni le code, ni la liste des
fichiers d'un dossier). Règle du projet : la carte des sites reste locale.
"""

from __future__ import annotations

import json
import posixpath
from collections.abc import Callable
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


MAX_BODY = 64 * 1024


class _Handler(SimpleHTTPRequestHandler):
    routes: dict[str, Path] = {}
    actions: dict[str, Callable[[dict], dict]] = {}

    def _send_json(self, status: HTTPStatus, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _same_machine(self) -> bool:
        """Requête venue de la carte servie ici (pas d'une autre page web)."""
        port = self.server.server_address[1]
        local = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in local:
            return False
        return origin is None or origin.removeprefix("http://") in local

    def do_POST(self) -> None:
        action = type(self).actions.get(urlsplit(self.path).path)
        if action is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not self._same_machine():
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MAX_BODY:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        try:
            body = json.loads(self.rfile.read(size))
            result = action(body)
        except (ValueError, KeyError, TypeError) as e:
            self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(e)})
            return
        except FileNotFoundError as e:
            msg = f"Fichier manquant ({e.filename}). Lancer d'abord : cascadelab build"
            self._send_json(HTTPStatus.CONFLICT, {"erreur": msg})
            return
        self._send_json(HTTPStatus.OK, result)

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


def make_server(
    routes: dict[str, Path],
    port: int = 8000,
    simulate: Callable[[dict], dict] | None = None,
    briefing: Callable[[dict], dict] | None = None,
    extra: dict[str, Callable[[dict], dict]] | None = None,
) -> ThreadingHTTPServer:
    """Serveur limité aux `routes`, joignable seulement depuis cette machine.

    `simulate` (facultatif) reçoit le scénario envoyé par la carte et renvoie un
    petit résumé JSON ; sans lui, `POST /api/simulate` répond 404. Idem pour
    `briefing` et `POST /api/briefing`. `extra` : autres actions (chemin → fonction).
    """
    actions = {"/api/simulate": simulate, "/api/briefing": briefing, **(extra or {})}
    attrs = {"routes": routes, "actions": {k: v for k, v in actions.items() if v}}
    handler = type("CarteHandler", (_Handler,), attrs)
    return ThreadingHTTPServer(("127.0.0.1", port), handler)
