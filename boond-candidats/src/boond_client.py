"""Client HTTP BoondManager (BasicAuth compte ou JWT Client + JSON:API)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from pathlib import Path
from typing import Any

import requests

from src.config_loader import load_boond_config, load_credentials
from src.dictionary import _fold

JWT_HEADER = {"alg": "HS256", "typ": "JWT"}


def _base64url_encode(raw: str) -> str:
    return (
        base64.urlsafe_b64encode(raw.encode("utf-8"))
        .rstrip(b"=")
        .replace(b"/", b"_")
        .replace(b"+", b"-")
        .decode("utf-8")
    )


def build_jwt(user_token: str, client_token: str, client_key: str) -> str:
    header = _base64url_encode(json.dumps(JWT_HEADER, separators=(",", ":")))
    payload = _base64url_encode(
        json.dumps(
            {
                "userToken": user_token,
                "clientToken": client_token,
                "time": int(time.time()),
                "mode": "normal",
            },
            separators=(",", ":"),
        )
    )
    signature = hmac.new(
        client_key.encode("utf-8"),
        f"{header}.{payload}".encode("utf-8"),
        hashlib.sha256,
    ).digest()
    sig = (
        base64.urlsafe_b64encode(signature)
        .rstrip(b"=")
        .replace(b"/", b"_")
        .replace(b"+", b"-")
        .decode("utf-8")
    )
    return f"{header}.{payload}.{sig}"


class BoondClient:
    def __init__(self, *, dry_run: bool = False) -> None:
        self.cfg = load_boond_config()
        self.dry_run = dry_run
        self.base_url = str(self.cfg.get("base_url") or "https://ui.boondmanager.com/api").rstrip("/")
        self.auth_mode = "dry-run"
        self._auth_header: dict[str, str] = {}
        if not dry_run:
            creds = load_credentials()
            self.auth_mode = creds["auth"]
            if self.auth_mode == "basic":
                token = base64.b64encode(
                    f"{creds['login']}:{creds['password']}".encode("utf-8")
                ).decode("ascii")
                self._auth_header = {"Authorization": f"Basic {token}"}
            else:
                jwt = build_jwt(creds["user_token"], creds["client_token"], creds["client_key"])
                self._auth_header = {"x-JWT-Client-BoondManager": jwt}

    def _headers(self) -> dict[str, str]:
        return {
            **self._auth_header,
            "Accept": "application/json",
        }

    def _url(self, path: str) -> str:
        if not path.startswith("/"):
            path = f"/{path}"
        return f"{self.base_url}{path}"

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        params: dict | None = None,
        files: dict | None = None,
        data: dict | None = None,
    ) -> dict[str, Any]:
        if self.dry_run:
            return {"dry_run": True, "method": method, "path": path, "json": json_body, "params": params}

        url = self._url(path)
        headers = self._headers()
        if files:
            resp = requests.request(
                method,
                url,
                headers=headers,
                params=params,
                files=files,
                data=data,
                timeout=60,
            )
        else:
            headers["Content-Type"] = "application/json"
            resp = requests.request(
                method,
                url,
                headers=headers,
                params=params,
                json=json_body,
                timeout=60,
            )
        if not resp.ok:
            text = resp.text[:500]
            raise RuntimeError(f"Boond HTTP {resp.status_code} {method} {path}: {text}")
        if resp.status_code == 204 or not resp.content:
            return {}
        return resp.json()

    def get_current_user(self) -> dict[str, Any]:
        return self.request("GET", "/application/current-user")

    def get_dictionary(self) -> dict[str, Any]:
        body = self.request("GET", "/application/dictionary")
        data = body.get("data") or {}
        if isinstance(data, dict) and "setting" in data:
            return data["setting"]
        attrs = data.get("attributes") if isinstance(data, dict) else {}
        if isinstance(attrs, dict) and "setting" in attrs:
            return attrs["setting"]
        return data if isinstance(data, dict) else {}

    def search_candidates(self, *, keywords: str, keywords_type: str = "lastName") -> list[dict]:
        body = self.request(
            "GET",
            "/candidates",
            params={"keywords": keywords, "keywordsType": keywords_type, "maxResults": 5},
        )
        data = body.get("data") or []
        if isinstance(data, dict):
            data = [data]
        return data

    def list_candidates(
        self,
        *,
        sources: list[int] | None = None,
        period: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        max_results: int = 500,
        page: int = 1,
    ) -> dict[str, Any]:
        """Liste paginée de candidats (filtres Boond optionnels)."""
        params: dict[str, Any] = {"maxResults": max_results, "page": page}
        if sources is not None:
            params["sources"] = "[" + ",".join(str(s) for s in sources) + "]"
        if period:
            params["period"] = period
        if start_date:
            params["startDate"] = start_date
        if end_date:
            params["endDate"] = end_date
        return self.request("GET", "/candidates", params=params)

    def list_candidate_actions(self, candidate_id: str) -> list[dict[str, Any]]:
        body = self.request("GET", f"/candidates/{candidate_id}/actions")
        data = body.get("data") or []
        if isinstance(data, dict):
            data = [data]
        return [item for item in data if isinstance(item, dict)]

    def find_candidate_action(
        self,
        candidate_id: str,
        *,
        type_of: int | None = None,
        title_contains: str | None = None,
    ) -> dict[str, Any] | None:
        """Retourne la plus ancienne action matching (évite les doublons récents)."""
        want_type = int(type_of) if type_of is not None else None
        needle = (title_contains or "").casefold().strip()
        matches: list[dict[str, Any]] = []
        for item in self.list_candidate_actions(candidate_id):
            attrs = item.get("attributes") or {}
            if want_type is not None:
                try:
                    if int(attrs.get("typeOf")) != want_type:
                        continue
                except (TypeError, ValueError):
                    continue
            if needle:
                title = str(attrs.get("title") or "")
                if needle not in title.casefold():
                    continue
            matches.append(item)
        if not matches:
            return None

        def _sort_key(it: dict[str, Any]) -> tuple:
            attrs = it.get("attributes") or {}
            created = str(attrs.get("creationDate") or attrs.get("startDate") or "")
            try:
                iid = int(str(it.get("id")))
            except (TypeError, ValueError):
                iid = 10**12
            return (created or "9999", iid)

        matches.sort(key=_sort_key)
        return matches[0]

    def create_candidate(self, attributes: dict[str, Any]) -> dict[str, Any]:
        payload = {"data": {"type": "candidate", "attributes": attributes}}
        return self.request("POST", "/candidates", json_body=payload)

    def update_candidate_information(self, candidate_id: str, attributes: dict[str, Any]) -> dict[str, Any]:
        payload = {
            "data": {
                "id": str(candidate_id),
                "type": "candidate",
                "attributes": attributes,
            }
        }
        return self.request("PUT", f"/candidates/{candidate_id}/information", json_body=payload)

    def update_candidate_administrative(
        self, candidate_id: str, attributes: dict[str, Any]
    ) -> dict[str, Any]:
        payload = {
            "data": {
                "id": str(candidate_id),
                "type": "candidate",
                "attributes": attributes,
            }
        }
        return self.request("PUT", f"/candidates/{candidate_id}/administrative", json_body=payload)

    def update_candidate_technical_data(
        self, candidate_id: str, attributes: dict[str, Any]
    ) -> dict[str, Any]:
        payload = {
            "data": {
                "id": str(candidate_id),
                "type": "technicalData",
                "attributes": attributes,
            }
        }
        return self.request("PUT", f"/candidates/{candidate_id}/technical-data", json_body=payload)

    def list_action_templates(self) -> list[dict[str, Any]]:
        body = self.request("GET", "/actions/templates")
        data = body.get("data") or []
        if isinstance(data, dict):
            data = [data]
        out: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            attrs = item.get("attributes") or {}
            out.append(
                {
                    "id": item.get("id"),
                    "title": attrs.get("title"),
                    "typeOf": attrs.get("typeOf"),
                    "content": attrs.get("content"),
                }
            )
        return out

    def get_action_template(self, template_id: str | int) -> dict[str, Any]:
        body = self.request("GET", f"/actions/templates/{template_id}")
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        attrs = data.get("attributes") or {}
        return {
            "id": data.get("id") or template_id,
            "title": attrs.get("title"),
            "typeOf": attrs.get("typeOf"),
            "content": attrs.get("content") or "",
        }

    def find_action_template_by_title(self, title: str) -> dict[str, Any] | None:
        """Résout un modèle d'action Boond (« Choisir un modèle ») par libellé."""
        want = _fold(title)
        if not want:
            return None
        matches: list[dict[str, Any]] = []
        for item in self.list_action_templates():
            if _fold(str(item.get("title") or "")) == want:
                matches.append(item)
        if not matches:
            return None
        chosen = matches[0]
        tid = chosen.get("id")
        if tid is None:
            return None
        full = self.get_action_template(tid)
        if not full.get("content"):
            full["content"] = chosen.get("content") or ""
        return full

    def create_action(
        self,
        *,
        candidate_id: str,
        type_of: int,
        text: str,
        title: str | None = None,
        start_date: str | None = None,
    ) -> dict[str, Any]:
        defaults = self.request("GET", "/actions/default", params={"candidate": str(candidate_id)})
        data = defaults.get("data") if isinstance(defaults.get("data"), dict) else {}
        attrs = dict(data.get("attributes") or {})
        attrs["typeOf"] = type_of
        attrs["text"] = text
        if title:
            attrs["title"] = title
        if start_date:
            attrs["startDate"] = start_date
            # end = start + 1h kept from defaults if present
        relationships = data.get("relationships") or {
            "dependsOn": {"data": {"id": str(candidate_id), "type": "candidate"}}
        }
        payload = {
            "data": {
                "type": "action",
                "attributes": attrs,
                "relationships": relationships,
            }
        }
        return self.request("POST", "/actions", json_body=payload)

    def get_action(self, action_id: str) -> dict[str, Any]:
        return self.request("GET", f"/actions/{action_id}")

    def update_action(self, action_id: str, attributes: dict[str, Any]) -> dict[str, Any]:
        """PUT partiel : attributes only (pas de relationships) pour préserver le lien candidat."""
        payload = {
            "data": {
                "id": str(action_id),
                "type": "action",
                "attributes": attributes,
            }
        }
        return self.request("PUT", f"/actions/{action_id}", json_body=payload)

    def upload_candidate_resume(self, candidate_id: str, pdf_path: str | Path) -> dict[str, Any]:
        path = Path(pdf_path)
        if not path.is_file():
            raise FileNotFoundError(f"CV introuvable : {path}")
        parsing = "true" if self.cfg.get("parsing", True) else "false"
        with path.open("rb") as fh:
            files = {"file": (path.name, fh, "application/pdf")}
            data = {
                "parentType": "candidateResume",
                "parentId": str(candidate_id),
                "parsing": parsing,
            }
            return self.request("POST", "/documents", files=files, data=data)

    @staticmethod
    def entity_id(response: dict[str, Any]) -> str | None:
        data = response.get("data")
        if isinstance(data, list):
            data = data[0] if data else None
        if not isinstance(data, dict):
            return None
        raw = data.get("id")
        return str(raw) if raw is not None else None
