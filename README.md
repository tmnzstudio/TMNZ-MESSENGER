# TMNZ GAME CALLER V15 — Messenger

Primera versión de mensajería con cuentas y una bandeja de conversaciones persistentes. Se conserva la V14 original dentro de la aplicación (cámara, filtros, llamadas por enlace, dominó, póker, Tortuga, blackjack y la mosca).

## Qué funciona
- Registro con nombre, usuario único (3–24 caracteres, letras, números y guion bajo) y contraseña (mín. 10 caracteres).
- Inicio/cierre de sesión, sesión en cookie HttpOnly y contraseña protegida mediante scrypt.
- Agregar por nombre de usuario; quienes te escriben aparecen en tus conversaciones.
- Mensajes de texto, 14 emojis y 10 stickers Mosca TMNZ.
- Mensajes almacenados incluso si el destinatario está desconectado; lectura en la siguiente sesión. Historial paginado y avisos de no leídos dentro de la aplicación.
- V14 original accesible con la flecha de retorno. Las invitaciones originales por enlace siguen abriéndose en su modo correspondiente.

## Publicación
**No es una página exclusivamente estática. GitHub Pages no ejecuta el servidor de mensajes.**
1. Crea un repositorio nuevo en GitHub: `TMNZ-MESSENGER`. No sustituyas la V14 publicada.
2. Descomprime este ZIP y sube a la raíz del repositorio `app.py`, `index.html`, `requirements.txt`, `README.md`, `.gitignore` y opcionalmente `test_app.py`.
3. En Render, crea un Web Service Python desde ese repositorio. Antes de contratar nada, comprueba los precios actuales. Build command: `pip install -r requirements.txt`. Start command: `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 app:application`.
4. Configura una base PostgreSQL persistente autorizada para esta aplicación. En Render, añade las variables de entorno `DATABASE_URL` (URL de conexión interna si la base está en el mismo entorno/región) y `TMNZ_PRODUCTION=1`. No publiques la URL ni la contraseña de la base en GitHub. La app crea sus tablas automáticamente. Se recomienda una base independiente para evitar mezclar datos con otros proyectos.
5. Cuando Render termine de desplegar, abre su URL HTTPS y prueba dos cuentas desde dos teléfonos. El chat original de llamadas requiere su servicio externo PeerJS/WebRTC y acceso a Internet.
6. Si se usa un dominio personalizado, configura HTTPS antes de utilizar cuentas reales.

Documentación: https://render.com/docs/deploys y https://render.com/docs/infrastructure-as-code

## Prueba local
Ejecuta `python3 app.py` y abre http://127.0.0.1:8000. La base SQLite queda en el archivo local `tmnz_local.sqlite3`. Para ejecutar pruebas automatizadas: `python3 test_app.py` (usa una base temporal, no la base real).

## Límites importantes
- Los mensajes persistentes son una primera versión: se refrescan cada 2,5 s cuando la app está visible. No envía notificaciones push al teléfono cerrado, ni llamadas entrantes en segundo plano.
- No hay cifrado de extremo a extremo: el servidor/base puede leer los mensajes. HTTPS y cookies Secure son requeridos en producción. No usar para conversaciones sensibles hasta completar seguridad y privacidad.
- No hay recuperación de contraseñas, grupos, bloqueo/denuncia, voz ni archivos en el buzón persistente. Las llamadas/funciones originales permanecen separadas.
- Pruebas automáticas verificaron registro, sesión, aislamiento entre conversaciones, llegada tras desconexión, stickers, lecturas y rechazo de solicitudes externas. No se verificó aún PostgreSQL real, despliegue Render, interfaz en un teléfono ni llamada en vivo.
- Antes de abrirlo al público, añadir moderación, bloqueo, recuperación, política de privacidad, eliminación de cuenta, controles de abuso persistentes y revisión de seguridad.
