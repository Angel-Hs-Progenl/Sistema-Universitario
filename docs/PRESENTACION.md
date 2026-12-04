# Presentación desde cero en otra computadora

El repositorio incluye el comando de preparación; **no incluye las bases locales del equipo, sus respaldos ni sus archivos `.env`**. Cada laptop crea su propia base PostgreSQL.

## Preparar la laptop

Instala Git, Node.js y Python según [INSTALACION.md](INSTALACION.md), y PostgreSQL 16 o Docker Desktop. En Windows, desde PowerShell en el repositorio:

```powershell
git pull --ff-only
npm ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Si aún no tienen el repositorio, primero clónenlo desde `https://github.com/Angel-Hs-Progenl/Sistema-Universitario.git` y entren a esa carpeta. No sobrescriban un `.env` existente ni copien el de otro equipo.

En `.env` de esa laptop, deja `APP_ENV=development`. Para Docker define `POSTGRES_PASSWORD` y coloca la misma contraseña en `DATABASE_URL`; usa el puerto `5433` de `.env.example`. Mantén Google y SMTP sin configurar para la demostración. Con PostgreSQL instalado, configura el usuario, contraseña y puerto locales; el usuario necesita permiso `CREATEDB`, y deben estar disponibles `pg_dump` y `pg_restore` de versión compatible. El comando solo acepta conexiones locales.

Inicia PostgreSQL (con Docker Desktop abierto si corresponde) y prepara el esquema inicial:

```powershell
.\scripts\start-db.ps1
.\.venv\Scripts\python.exe scripts/database.py migrate
```

## Dejar la aplicación vacía con cuentas ficticias

```powershell
.\scripts\prepare-demo.ps1
```

Este comando detiene los servidores registrados de SIACA, comprueba PostgreSQL y realiza lo siguiente:

1. Respalda la base configurada y sus adjuntos privados.
2. Restaura el respaldo en otra base y compara cantidades y huellas de las filas; también verifica los archivos copiados.
3. Crea una base nueva, aplica las migraciones y registra solo nueve cuentas ficticias.
4. Configura otro directorio de adjuntos y desactiva Google, SMTP e IA externa para ese entorno.
5. Cambia el `.env` local y vuelve a iniciar la aplicación en `http://127.0.0.1:5173/`.

**No borra bases, tablas ni registros anteriores.** Cada ejecución crea otra base vacía; no es necesario repetirla solo para iniciar los servidores. Si la preparación falla antes de activar el entorno, se conserva la configuración anterior. Detén otras instancias de la API que hayas iniciado manualmente; el script no cierra procesos ajenos. El puerto 8000 debe estar libre durante el cambio.

Los expedientes, solicitudes, convocatorias, cuestionarios, grupos, periodos, asignaciones, respuestas, avisos e historial empiezan vacíos. Durante la exposición, el equipo debe crear la configuración necesaria desde cada rol antes de que el estudiante responda evaluaciones o solicite becas. Titulación permite crear el expediente y completar perfil/documentos desde cero.

En el acceso de desarrollo aparecen nueve botones: Estudiante, Otro estudiante, Docente, Servicios Escolares, Tesorería, Vinculación, Comité de Becas, Auditoría y Administración. Cada botón rellena las credenciales; después se pulsa **Iniciar sesión**. Contraseña ficticia común: `Demo-UTO-2026!`. No se elige ni concede un rol al iniciar sesión: FastAPI verifica la cuenta prehabilitada. Los perfiles académicos están vacíos y se completan durante el recorrido.

No ejecutes `backend/manage.py seed-demo` después: ese seed agrega expedientes y resultados de ejemplo. El comando `seed-demo-accounts` solo crea las cuentas en una base sin usuarios; no sustituye el respaldo ni la preparación completa.

## Volver a una base conservada

```powershell
# Volver a la base que estaba activa antes de la última preparación:
.\scripts\prepare-demo.ps1 -Action previous

# Reabrir esa última base de presentación, conservando lo ya demostrado:
.\scripts\prepare-demo.ps1 -Action presentation
```

Estas acciones cambian la configuración y reinician los servidores; no vacían ninguna base. Los perfiles del par más reciente se referencian desde `data/demo/latest.json`; cada preparación anterior conserva sus archivos en su propio subdirectorio. Todo `data/`, incluidos los respaldos y perfiles privados, permanece ignorado por Git. No lo compartas para transportar la aplicación.

Después de apagar la laptop, para continuar en la base que quedó seleccionada:

```powershell
.\scripts\start-db.ps1
.\scripts\start-local.ps1
```

En otros sistemas operativos, con PostgreSQL iniciado y la API detenida, el equivalente es `python scripts/prepare_demo.py create`, `previous` o `presentation`, utilizando el Python del entorno virtual. Después inicia frontend/backend según INSTALACION.md. Esta ruta Python no gestiona los servidores web.

La demostración es local, usa datos ficticios y no acredita integraciones institucionales ni operación productiva.
