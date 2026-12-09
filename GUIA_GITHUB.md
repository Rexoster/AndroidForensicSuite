# Android Forensic Suite 0.40.0 — primera publicación y futuras actualizaciones

Este ZIP es el repositorio **fuente**, no contiene un EXE compilado. Windows x64 es el objetivo; GitHub Actions construirá el ejecutable cuando el propietario configure y ejecute el flujo. No se ha publicado nada desde aquí. Para actualizaciones sin credenciales en el EXE se requiere que los assets de Releases sean públicos; este diseño toma el repositorio de GitHub Actions como origen. Si el código debe permanecer privado, no lo publiques: hace falta un repositorio de distribución separado y adaptar la identidad de publicación.

## Primera vez

1. Crea un repositorio `AndroidForensicSuite` en GitHub con rama `main`. Decide la visibilidad antes de subir el código. No subas casos, imágenes de teléfonos ni claves.
2. Descomprime este ZIP. Sube **el contenido** de `AndroidForensicSuite` a la raíz del repositorio, incluidos `.github/`, `.gitignore`, `ci/`, `tests/` y `patches/`. Puedes clonar el repositorio en GitHub Desktop, copiar los archivos dentro del clon y hacer Commit + Push. GitHub Desktop no necesita Python. No subas el ZIP como único archivo. En el Explorador activa mostrar archivos ocultos si necesitas comprobar `.github`.
3. Configura protección de `main` y revisiones de Pull Requests si tu plan lo permite. Activa Dependabot y alertas de seguridad. En Settings → Environments crea `release`, limita a `main`, y exige aprobación previa donde esté disponible.
4. Genera **una sola vez** tu clave Ed25519 de publicación en un equipo confiable. Puedes usar un Codespace del repositorio si no tienes Python local, pero es preferible generar y conservar el respaldo de la clave fuera de GitHub. En una terminal confiable:

   ```bash
   python -m pip install --index-url https://pypi.org/simple --only-binary=:all: cryptography==51.0.1
   python ci/generate_key.py
   ```

   Guarda la clave privada de `~/afs-signing-private.hex` en un medio seguro; no la publiques ni la pegues en chats. El script imprime **solo la clave pública**. En Settings → Secrets and variables → Actions → Variables crea `AFS_PUBLIC_KEY` con esa clave pública (64 caracteres hex). En Settings → Environments → release → Environment secrets crea `AFS_PRIVATE_KEY` con el contenido de `afs-signing-private.hex` (64 hex). Nunca uses una variable pública para la clave privada. Si ejecutas la generación en un Codespace, protege y retira la copia privada del entorno tras respaldarla. No vuelvas a generar la clave en cada versión.
5. En Actions, abre «Compilar y publicar EXE Windows», Run workflow sobre `main`. Marca `first_release` para la primera publicación; deja `publish` desmarcado para obtener primero un candidato. El flujo resuelve dependencias, verifica hashes, ejecuta pruebas, genera el runtime, firma el manifiesto, compila el Setup y prueba su instalación en la máquina virtual. Una prueba fallida bloquea la entrega. Descarga el artefacto `AFS-Windows-x64` si la ejecución termina correctamente.
6. Revisa el candidato antes de distribuir: el Setup no incluye firma Authenticode de Windows, y no existe validación independiente del antivirus. Cuando se autorice publicar, repite el flujo con `first_release` y `publish` marcados (solo si no existe release previa). Aparecerán los assets en Releases. Un release no se debe sobreescribir; si falla, corrige y usa una versión nueva. Para releases siguientes desmarca `first_release`.
7. Instala una única vez `AndroidForensicSuite_Setup.exe`. El Setup contiene Python integrado, Tk, Pillow, pyewf y cryptography; abre el Centro de dependencias para instalar los motores externos faltantes desde fuentes supervisadas. El asistente puede requerir confirmaciones, WinGet y red. No requiere reinstalar el Setup para actualizar el runtime después.

## Uso de las actualizaciones

- Al abrir el EXE instalado desde el acceso directo, verifica el runtime activo y consulta la última versión publicada. No envía evidencias ni los datos de tu proyecto.
- En «Actualizaciones», puedes descargar y verificar la versión siguiente y pulsar «Activar y reiniciar». Marca «Descargar automáticamente al estar inactivo; activar al cerrar» si deseas automatizar el proceso en siguientes arranques. En ese modo la descarga se prepara cuando no hay proyecto abierto ni operación activa; la activación se hace al cierre normal y la versión nueva se abre la próxima vez. No fuerza el cierre de trabajos.
- Si tienes exactamente la versión base, solo se descargan archivos nuevos/modificados del runtime; si saltaste versiones, se descarga el runtime completo sin reinstalar. El código Python empaquetado cambia dentro del EXE, así que el parche puede incluir un EXE entero y ocupar varios MB. Se valida la totalidad del candidato, no solo los archivos modificados. Se conserva la versión anterior y la configuración común fuera del runtime.
- El acceso directo «Restaurar versión anterior» permite revertir a la versión inmediatamente anterior verificada. El sistema conserva la versión máxima vista para impedir la instalación automática de versiones antiguas. El estado local no constituye una barrera contra alguien con control de la cuenta Windows.
- El lanzador estable, el Setup y la clave raíz no se actualizan mediante este formato de runtime. Cambios de ese protocolo, del lanzador o rotación de clave requieren una migración segura independiente; no sustituyas la clave a ciegas. Las versiones antiguas ocupan espacio y no se eliminan automáticamente en esta edición.

## Futuras modificaciones: subir un solo parche al repositorio

Un parche de código Git no es lo mismo que el parche binario que descarga el usuario. Ambos flujos están preparados.

1. Partiendo del commit actual del repositorio, realiza modificaciones y aumenta `engine.VERSION`, `setup_core.VERSION` y las referencias de interfaz/pruebas cuando corresponda. Crea un archivo con `git diff --binary HEAD > ../AFS_v0.41.patch` (incluye los archivos nuevos con `git add -N ruta` antes de generar el diff). No mezcles cambios ajenos.
2. En el repositorio, sube únicamente el archivo `.patch` a `patches/` y haz commit en `main` o mediante un PR que se fusione a `main`. No hace falta volver a subir toda la aplicación.
3. Actions → «Preparar parche de código para revisión» → Run workflow. Escribe solo el nombre `AFS_v0.41.patch`. El flujo aplica el parche en una rama `review-patch/...`, verifica rutas y modos permitidos y no ejecuta el código del parche en ese job. Revisa la rama y abre Pull Request contra `main`. Si el parche no corresponde a la versión base, se rechaza. Los cambios del workflow/CI y nuevos directorios requieren un PR Git convencional; deliberadamente no se permiten por este mecanismo.
4. Revisa el diff, espera las pruebas y fusiona. Ejecuta «Compilar y publicar EXE Windows» sin `first_release`, con `publish` cuando esté aprobado. GitHub descargará el manifiesto firmado anterior y generará el nuevo paquete incremental y uno completo de respaldo. No se modifican releases anteriores.
5. El EXE instalado consulta Releases y obtiene la actualización. No es necesario volver a instalar Python, AFS ni los motores externos.

## Archivos generados por CI (previstos)

- `AndroidForensicSuite_Setup.exe`: instalador inicial Windows x64.
- `afs-manifest.json`: manifiesto con firma Ed25519 y hashes SHA-256 de todos los archivos del runtime.
- `afs-patch-0.40.0-to-0.41.0.zip`: ejemplo de parche binario de la siguiente publicación.
- `afs-full-0.40.0.zip`: runtime completo para actualización desde cualquier base anterior admitida.
- `SHA256SUMS.txt`, `build-wheels.lock`, `build-dependencies.txt`, `release-check.json`, `installed-check.json`: registros de integridad y compilación.

## Qué no está validado todavía

Las pruebas locales se hicieron en Linux, con 24 vistas gráficas y paquetes de actualización sintéticos. No se ha ejecutado el workflow real en GitHub ni se ha producido un EXE Windows en esta sesión. El primer build puede revelar incompatibilidades de empaquetado. La firma del manifiesto no sustituye Authenticode ni auditoría independiente. Las dependencias externas requieren instalación/validación real en Windows; la disponibilidad de versiones y assets puede cambiar. No se certifica ausencia de vulnerabilidades. No se han incorporado funciones forenses que antes estaban pendientes (MTP directo, adquisición física, cifrado integral activo); no se eliminó código previo.
