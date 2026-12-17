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

## Certificado de SIACA con DuckDNS y puerto público 1443

El 17 de diciembre de 2026 se comprobó que SIACA escucha en `10.10.0.167`, que `189.199.68.130:1443` llega a su Nginx y que `siacautoriental.duckdns.org` apunta a esa IP pública. Talentlink conserva el puerto público 443 en el servidor `10.10.0.166`. La prueba con `-k` solo confirmó conectividad: el certificado actual de SIACA no tiene una cadena de confianza pública. No usar `-k` como configuración de usuarios.

Como el puerto público 80 pertenece a Talentlink, la validación HTTP-01 no llega a SIACA. [DuckDNS admite TXT para DNS-01](https://www.duckdns.org/spec.jsp), y [Certbot permite renovarlo con hooks](https://eff-certbot.readthedocs.io/en/stable/using.html#manual). El script `scripts/certbot_duckdns.py` actualiza el TXT de `siacautoriental` y, tras cada validación, refresca su IP pública. No utiliza `clear=true`: tras la primera prueba algunos resolvedores devolvieron temporalmente un registro A vacío, aunque los servidores autoritativos ya servían la IP correcta. No contiene ni imprime el token. Su copia ejecutada por Certbot debe pertenecer a root fuera del checkout, porque el checkout puede ser modificado por el usuario de despliegue.

```bash
sudo apt-get install -y certbot dnsutils
sudo install -d -o root -g root -m 700 /usr/local/libexec/siaca
sudo install -o root -g root -m 700 scripts/certbot_duckdns.py /usr/local/libexec/siaca/certbot_duckdns.py
sudo python3 /usr/local/libexec/siaca/certbot_duckdns.py setup
```

`setup` solicita el token de DuckDNS sin mostrarlo y lo guarda en `/etc/siaca/duckdns-token`, propiedad de root y modo 600. No pegarlo en chats, comandos, `.env` compartidos ni capturas. La emisión solicita de forma interactiva el correo de contacto de Certbot y la aceptación de sus términos:

```bash
sudo certbot certonly --manual --preferred-challenges dns \
  --manual-auth-hook '/usr/bin/python3 /usr/local/libexec/siaca/certbot_duckdns.py auth' \
  --manual-cleanup-hook '/usr/bin/python3 /usr/local/libexec/siaca/certbot_duckdns.py cleanup' \
  --deploy-hook 'nginx -t && systemctl reload nginx' \
  -d siacautoriental.duckdns.org
```

Antes de sustituir el certificado, respaldar `/etc/nginx/sites-enabled/siaca` **fuera de** `sites-enabled`. En el bloque TLS de ese sitio, usar `ssl_certificate /etc/letsencrypt/live/siacautoriental.duckdns.org/fullchain.pem;` y `ssl_certificate_key /etc/letsencrypt/live/siacautoriental.duckdns.org/privkey.pem;`. Incluir el dominio en `server_name`. Conservar `proxy_set_header Host $http_host;` en `/api/` y en el callback exacto; `$host` elimina `:1443` y el backend en `production` rechazaría la petición. Mantener `X-Forwarded-Proto $scheme` porque SIACA termina TLS directamente en su Nginx. Validar con `sudo nginx -t` antes de recargar.

Verificar la URL pública **sin** `-k` y la renovación de prueba con `sudo certbot renew --dry-run`; comprobar que `certbot.timer` esté habilitado. Registrar en Google Cloud el retorno exacto `https://siacautoriental.duckdns.org:1443/api/v1/auth/google/callback` solo cuando el certificado y la URL ya funcionen. `APP_ORIGIN` deberá ser `https://siacautoriental.duckdns.org:1443`; el modo `production` exige además SMTP configurado y cuenta administradora real. La configuración de DNS dinámico, la aprobación institucional de Google y la comprobación de un acceso completo quedan pendientes.
