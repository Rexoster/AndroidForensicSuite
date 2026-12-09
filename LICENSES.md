# Componentes de terceros
No se redistribuyen binarios ni código de las herramientas externas en este ZIP. El instalador utiliza WinGet con identificadores exactos y deja visibles los acuerdos del proveedor; no desactiva la verificación de hash. El usuario puede desmarcar cualquier componente. La disponibilidad depende del catálogo y la plataforma.

- Python: https://docs.python.org/3/license.html
- Android Platform-Tools: https://developer.android.com/tools/releases/platform-tools (condiciones SDK)
- PhotoRec/TestDisk: https://www.cgsecurity.org/wiki/TestDisk_Download (GPL)
- FFmpeg/FFprobe/FFplay: https://ffmpeg.org/legal.html (LGPL/GPL según compilación; paquete Gyan)
- ExifTool: https://exiftool.org/ (licencia Perl; paquete de Windows de Oliver Betz)
- Sleuth Kit, FQLite y ALEAPP: descarga de publicaciones oficiales GitHub, solo con digest SHA-256, sin redistribución en el ZIP. libewf y Pillow: instalación de wheels desde PyPI con hashes. Sujetos a sus respectivas licencias y avisos incluidos por cada proveedor. Java: Eclipse Temurin (GPLv2 con Classpath Exception), WinGet. No se garantiza que los paquetes estén disponibles para cada arquitectura.
- WinGet: https://learn.microsoft.com/windows/package-manager/winget/install

Esto no constituye una auditoría jurídica de redistribución. Ningún acuerdo se acepta en nombre del usuario.

- SQLite CLI: https://www.sqlite.org/copyright.html ; instalación mediante WinGet `SQLite.SQLite`. No se redistribuye el ejecutable.

- cryptography: https://cryptography.io/ ; dependencia opcional para respaldos cifrados (Apache-2.0 o BSD-3-Clause). No se distribuye en este ZIP. `Instalar_cifrado.bat` ofrece instalar una wheel desde PyPI con confirmación; no utiliza el coordinador de wheels con hashes fijados. Antes de redistribuir un EXE compilado, revisar también las dependencias transitivas y avisos de licencia.
