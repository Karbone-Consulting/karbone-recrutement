"""Chargement de la configuration Boond (YAML + credentials JSON)."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "data"
BOOND_YAML = CONFIG_DIR / "boond.yaml"
CREDENTIALS_PATH = DATA_DIR / "boond-credentials.json"
CREDENTIALS_EXAMPLE = CONFIG_DIR / "boond-credentials.example.json"


def load_boond_config() -> dict:
    if not BOOND_YAML.is_file():
        return {"enabled": True, "upload_cv": True, "parsing": True}
    with BOOND_YAML.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_credentials() -> dict:
    if not CREDENTIALS_PATH.is_file():
        raise FileNotFoundError(
            f"Credentials Boond absents : {CREDENTIALS_PATH}\n"
            f"Copiez {CREDENTIALS_EXAMPLE} vers data/boond-credentials.json.\n"
            "Mode simple (compte) : login + password.\n"
            "Mode JWT : user_token + client_token + client_key."
        )
    # utf-8-sig : un fichier ecrit par PowerShell ou le Bloc-notes porte un BOM.
    with CREDENTIALS_PATH.open(encoding="utf-8-sig") as fh:
        doc = json.load(fh)

    auth = str(doc.get("auth") or "").strip().lower()
    has_basic = bool(str(doc.get("login") or "").strip() and str(doc.get("password") or "").strip())
    has_jwt = all(str(doc.get(k) or "").strip() for k in ("user_token", "client_token", "client_key"))

    if not auth:
        if has_basic and not has_jwt:
            auth = "basic"
        elif has_jwt:
            auth = "jwt"
        else:
            auth = "basic"

    if auth == "basic":
        for key in ("login", "password"):
            if not str(doc.get(key) or "").strip():
                raise ValueError(f"Champ manquant dans boond-credentials.json : {key}")
        return {"auth": "basic", "login": doc["login"].strip(), "password": doc["password"]}

    if auth == "jwt":
        for key in ("user_token", "client_token", "client_key"):
            if not str(doc.get(key) or "").strip():
                raise ValueError(f"Champ manquant dans boond-credentials.json : {key}")
        return {
            "auth": "jwt",
            "user_token": doc["user_token"].strip(),
            "client_token": doc["client_token"].strip(),
            "client_key": doc["client_key"].strip(),
        }

    raise ValueError(f"auth inconnu dans boond-credentials.json : {auth!r} (basic ou jwt)")
