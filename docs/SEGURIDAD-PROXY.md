# Seguridad del proxy y revisión de configuración · CR-005

Esta guía cubre el transporte entre Nginx y FastAPI. La instalación pública con dos servidores sigue pendiente; las comprobaciones locales no acreditan el certificado ni el proxy exterior.

## Compartir únicamente nombres de variables

Desde la raíz del proyecto en Ubuntu, este comando lee `.env` y muestra solo los nombres definidos. No imprime valores, contraseñas ni URL de conexión:

```bash
python3 - <<'PY'
import re
from pathlib import Path

names = set()
for line in Path('.env').read_text(encoding='utf-8').splitlines():
    match = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=', line)
    if match:
        names.add(match.group(1))
for name in sorted(names):
    print(name)
PY
```

Para el despliegue importan `APP_ENV`, `APP_ORIGIN`, `APP_ORIGINS` (opcional), `DATABASE_URL`, `POSTGRES_PASSWORD`, `POSTGRES_PORT`, `DATA_DIR`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_STARTTLS`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` y `GOOGLE_EXCEPTION_EMAILS` (opcional). Compartir solo estos nombres cuando se pida revisar la configuración. `backend/check_google_access.py` informa validación y presencia de credenciales sin imprimir valores del entorno ni el callback.

## Cómo llega HTTPS a FastAPI

El navegador abre HTTPS en Nginx. Nginx reenvía la petición a Uvicorn por `127.0.0.1:8000` y fija `Host` y `X-Forwarded-Proto`. Uvicorn convierte el protocolo reenviado en `request.url.scheme` únicamente cuando la conexión proviene de una IP configurada como proxy confiable. En modo `production`, FastAPI exige que ese esquema sea `https` y que `Host` coincida con el host de `APP_ORIGIN`. También valida por separado que `APP_ORIGIN` y cada entrada de `APP_ORIGINS` sean orígenes HTTPS sin ruta ni credenciales.

El proceso de Uvicorn debe escuchar solo en loopback y confiar solo en el Nginx local:

```bash
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-access-log
```

El Nginx de SIACA ya usa `proxy_set_header Host $host` y `proxy_set_header X-Forwarded-Proto $scheme` al recibir HTTPS directamente en 443. En esa ruta, `$scheme` vale `https`. Si el Nginx público de otro servidor termina TLS y luego llama a SIACA por HTTP, `$scheme` en SIACA vale `http`: esa variante necesita una ruta dedicada y restringida al proxy público que establezca el protocolo externo de forma confiable. La ruta pública y el transporte entre servidores se definirán al tener acceso a la configuración de ambos. Ningún proxy debe aceptar `X-Forwarded-Proto` enviado directamente por el navegador como prueba de HTTPS.

El control de host y esquema se aplica también a `/api/health` en `production`; su comprobación debe pasar por el proxy configurado. La API no comprueba por sí misma la cadena de confianza del certificado presentado al navegador. La configuración Nginx debe limitar el tamaño de solicitud y evitar que las consultas del callback OAuth queden en los logs; Uvicorn se inicia con `--no-access-log`.

`X-Forwarded-For` influye en `request.client.host`, usado por el limitador de intentos. Con dos proxies, su cadena y la IP confiable deben verificarse antes de atribuir una IP a cada persona. El límite actual es local a un proceso y sigue pendiente un control compartido para varios workers.
