"""Emite un ID token OIDC de Google a partir de las credenciales ADC de usuario.

Uso (imprime el token por stdout; no lo guardes en el repositorio):
    CLOUD_RUN_ID_TOKEN="$(python scripts/adc_id_token.py)" ./scripts/cloud_evidence.sh

Sirve cuando gcloud no tiene una cuenta activa pero existen credenciales
Application Default Credentials (`gcloud auth application-default login`).
Cloud Run acepta el ID token del usuario si este tiene roles/run.invoker.
"""
import json
import os
import sys
import urllib.parse
import urllib.request

path = os.environ.get(
    "GOOGLE_APPLICATION_CREDENTIALS",
    os.path.expanduser("~/.config/gcloud/application_default_credentials.json"),
)
cred = json.load(open(path, encoding="utf-8"))
if cred.get("type") != "authorized_user":
    sys.exit("ADC no es de tipo authorized_user; usa gcloud auth print-identity-token")
data = urllib.parse.urlencode({
    "grant_type": "refresh_token",
    "refresh_token": cred["refresh_token"],
    "client_id": cred["client_id"],
    "client_secret": cred["client_secret"],
}).encode()
with urllib.request.urlopen("https://oauth2.googleapis.com/token", data=data, timeout=30) as r:
    tok = json.load(r).get("id_token")
if not tok:
    sys.exit("La respuesta no trae id_token (falta el scope openid en ADC)")
print(tok)
