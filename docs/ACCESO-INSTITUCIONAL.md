# Google Workspace, teléfono y perfil

CR-005, 13 de octubre de 2026. El líder confirmó Google Workspace y eligió teléfono vinculado + contraseña del portal. Se amplía el núcleo compartido; no se crea un segundo sistema de usuarios, roles o sesiones.

## Métodos disponibles

**Google:** flujo OpenID Connect implementado. Por defecto solo admite cuentas de Google Workspace con correo `@utdeoriental.edu.mx`, verificado, y `hd=utdeoriental.edu.mx`. El 12 de diciembre de 2026 el líder confirmó el dominio actual y autorizó preparar excepciones futuras por correo exacto. Una cuenta nueva crea una solicitud sin rol; Administración debe aprobarla. El botón permanece deshabilitado cuando faltan las credenciales OAuth y no simula una autorización externa.

**Correo y contraseña del portal:** las cuentas institucionales se habilitan previamente por CLI. La contraseña pertenece a esta aplicación; nunca se pide la contraseña de Google. En producción solo se admiten usuarios cuyo correo pertenece exactamente a `utdeoriental.edu.mx`. Las cuentas demo/test se reservan a entornos no productivos.

**Teléfono y contraseña del portal:** el número debe estar vinculado explícitamente a una cuenta por un operador autorizado. No usa SMS. Un dato de contacto guardado por el estudiante no prueba titularidad y no modifica la credencial de acceso. Se aceptan 10 dígitos de México, normalizados con +52, o formato internacional con + y código de país.

## Configuración real de Google

1. El responsable de Google Workspace/Cloud de la universidad valida la aplicación, su pantalla de consentimiento y la política institucional que corresponda. La prueba local del 12 de diciembre de 2026 configuró un cliente interno en un proyecto de la organización; no implica autorización para el despliegue.
2. Crear un cliente OAuth de tipo aplicación web. Para el desarrollo local documentado, autorizar exactamente `http://127.0.0.1:5173/api/v1/auth/google/callback`. Para el despliegue, usar HTTPS y el APP_ORIGIN real; no mezclar localhost con 127.0.0.1.
3. Guardar `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` en el `.env` local o gestor de secretos del servidor. `.env.example` contiene variables vacías, nunca credenciales. Reiniciar la API después de configurarlas.
4. Provisionar al menos una cuenta administradora mediante la CLI del portal y comprobar que puede iniciar sesión. Las cuentas existentes conservan sus roles. Las nuevas identidades verificadas por Google quedan sin rol hasta su revisión en **Acceso y roles**.
5. Probar con cuentas autorizadas: solicitud pendiente, bloqueo de módulos, dictamen administrativo, nuevo inicio de sesión, rechazo, correo externo, cancelación y cierre. No publicar tokens, códigos OAuth o HAR de esas pruebas.

En el servidor, ejecutar `python backend/check_google_access.py --database` desde la raíz del proyecto. Solo imprime validación, presencia de configuración y conteos, nunca secretos, correos, URL de base ni el callback. El callback para registrar en Google Cloud es `APP_ORIGIN` seguido de `/api/v1/auth/google/callback`; obtenerlo de la configuración privada al hacer el registro. El comando no comprueba el certificado, el proxy ni la configuración del cliente en Google; verificar esos puntos y realizar una prueba real aparte. [Seguridad del proxy y revisión de nombres de variables](SEGURIDAD-PROXY.md). Si la aplicación OAuth es interna de Workspace, una excepción externa necesitará además una política de audiencia que permita su cuenta.

Para probar primero en el equipo local, mantener `APP_ENV=development` y `APP_ORIGIN=http://127.0.0.1:5173`, registrar exactamente `http://127.0.0.1:5173/api/v1/auth/google/callback` en un cliente OAuth web de pruebas y guardar sus credenciales solo en el `.env` ignorado. Ejecutar `python backend/check_google_access.py --local --database`. Google permite HTTP únicamente para localhost y direcciones de loopback; no usar esa excepción para un servidor público. El cliente OAuth de pruebas puede ser distinto del cliente del servidor.

La documentación de [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect) distingue el selector de dominio de la comprobación del claim `hd`. El selector no es una barrera de seguridad: por defecto, el servidor exige correo del dominio exacto `utdeoriental.edu.mx`, `hd` idéntico, `email_verified=true` y nonce correcto. Las excepciones se comprueban por correo exacto. La biblioteca oficial verifica firma, audiencia, emisor y vencimiento con un margen de reloj de 120 segundos observado en la prueba local. También se usan PKCE S256, state de un solo uso, vencimiento de cinco minutos y vínculo con el navegador.

La identidad externa se conserva por su `sub` estable. Una cuenta existente se vincula por correo verificado sin cambiar su rol. Una cuenta nueva se crea sin rol y con acceso pendiente; declara datos para revisión, pero Google no verifica matrícula, carrera ni cargo. Un `sub` ya vinculado no se reemplaza automáticamente por otro. Cambios de correo/identidad institucional requieren operación y revisión; no reutilizar cuentas de egresados para otras personas.

## Administración de solicitudes · CR-019

El módulo **Acceso y roles** es exclusivo de `administrador`. Muestra correo, nombre comunicado por Google, dominio, fecha de verificación, nombre y función declarados, área o carrera e identificador proporcionado por la persona. Administración comprueba esos datos por el procedimiento institucional y registra un motivo antes de aprobar con rol o devolver. Las solicitudes incompletas no pueden aprobarse. Los cambios de rol exigen motivo, impiden cambiarse el propio rol y revocan las sesiones de la cuenta afectada. La persona debe iniciar sesión de nuevo. Los permisos finales se comprueban en FastAPI, además de la navegación por rol.

`GOOGLE_EXCEPTION_EMAILS` admite correos exactos separados por comas; por defecto está vacío. No admite dominios completos ni comodines. Una excepción aún requiere `email_verified=true`, token válido, nonce y revisión administrativa; no concede rol por sí sola. No se borran cuentas existentes ni se reasignan roles al cambiar esta política. Los métodos de contraseña de cuentas previamente provisionadas y las cuentas demo de desarrollo se conservan; una cuenta creada solo mediante Google no recibe una contraseña del portal.

Se solicitan únicamente openid/email: no Drive, contactos o documentos. No se almacenan access tokens ni refresh tokens. Se conserva la sesión existente de ocho horas con cookie HttpOnly/SameSite Strict y CSRF. El intento OAuth usa una cookie temporal HttpOnly/SameSite Lax porque el regreso desde Google es una navegación externa; se elimina al completar/cancelar el intento.

## Vincular un teléfono

Antes de operar, confirmar titularidad y autorización por el procedimiento de la universidad; esta versión no automatiza esa comprobación. La herramienta exige cuenta administradora y su contraseña del portal. Se ejecuta en el servidor autorizado:

```powershell
.venv/Scripts/python.exe backend/manage.py link-phone --actor administrador@utdeoriental.edu.mx --email cuenta@utdeoriental.edu.mx --phone +CODIGO_NUMERO_AUTORIZADO
```

El número del comando es un marcador que debe sustituirse localmente. No copiar números reales a issues, chats, capturas o scripts versionados. Para retirar la vinculación, usar `--remove` en lugar de `--phone`. El comando no imprime el número y solicita la contraseña sin mostrarla. Considerar también el historial local del shell al operar con datos reales.

La base impone unicidad del número. Cambio, evento de auditoría y revocación de sesiones se confirman en una transacción; un número duplicado revierte toda la operación. La auditoría registra cuenta afectada, actor, acción y fecha. Una cuenta administradora no obtiene permisos para validar pagos o liberaciones por operar esta herramienta.

## Perfil y menú de cuenta

El avatar es un icono local de perfil, sin descarga de fotografías de Google ni subida de imágenes personales. Por clic se abre una lista con identidad, rol, Editar perfil y Cerrar sesión; el estudiante tiene además acceso a sus datos de titulación. Escape cierra y devuelve el foco; también cierra al salir con teclado o hacer clic fuera.

Editar perfil cambia únicamente el nombre visible. Correo, rol, teléfono vinculado y nombre legal del expediente no se alteran mediante ese formulario. La actualización exige sesión/CSRF y se audita. No se expone una acción de “cambiar rol” o “vincular teléfono” sin un procedimiento autorizado.

## Migración y operación

Alembic 0003 añade campos de vinculación y nombre visible, oauth_attempts y account_events. Es aditiva; no borra ni migra el teléfono del perfil automáticamente. Antes de actualizar un entorno institucional, respaldar y probar la migración en una copia autorizada. No usar downgrade como reparación: elimina estos campos y eventos.

Los logs SQL ocultan parámetros y el manejador HTTP no imprime detalles de excepciones que puedan incluir datos privados. El inicio local desactiva access logs de Uvicorn para evitar códigos OAuth en URLs. En el proxy/servidor de producción también se deben omitir las consultas del callback. Tokens, exports OAuth, estados del navegador, HAR y trazas se excluyen de Git.

Pendientes de implantación: cliente OAuth del servidor HTTPS y aprobación institucional de su uso, procedimiento de comprobación de solicitudes, revisión de vinculación/reciclaje de números, límites de intentos compartidos entre workers, retención de auditoría, HTTPS/SMTP y pruebas externas de seguridad. Las pruebas automatizadas usan tokens firmados y certificados efímeros, más respuestas simuladas del proveedor. La prueba manual local del 12 de diciembre de 2026 sí completó un acceso real con Google Workspace y creó una solicitud pendiente; no valida el despliegue del servidor.
