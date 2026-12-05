# Descargador de correos de Gmail

Guarda en tu Mac o servidor Linux los mensajes de un remitente y sus adjuntos originales. Cada mensaje tiene su propia carpeta, incluso si comparte hilo con otro. La herramienta consulta directamente la API oficial de Gmail y procesa el contenido en tu equipo, sin IA ni envíos a otros servicios.

Para empezar, abre **Code → Download ZIP** en GitHub y descomprime el proyecto, o clona el repositorio con Git. Abre una terminal en la carpeta que contiene `descargar_correos.py`. Cada instalación usa su propio cliente OAuth. Los mensajes, sus adjuntos y el índice se guardan en `descargas/`. Git ignora esa carpeta, los archivos JSON y los entornos virtuales locales.

## 1. Crea un proyecto en Google Cloud

Abre Google Cloud Console con la cuenta que administrará el proyecto. Abre el selector de proyectos de la barra superior, pulsa **Nuevo proyecto**, escribe **Importador de cotizaciones** y pulsa **Crear**. Si usas Google Workspace y quieres acceso interno, crea el proyecto dentro de tu organización. Una vez creado, vuelve al selector y selecciona el proyecto. Comprueba el nombre en la barra superior y, si tienes proyectos con nombres parecidos, verifica también el ID en el selector. [Google Cloud Console](https://console.cloud.google.com/) · [Guía de creación de proyectos](https://developers.google.com/workspace/guides/create-project)

## 2. Habilita Gmail API

En **APIs y servicios → Biblioteca**, busca **Gmail API**, abre su ficha y pulsa **Habilitar**. Si ves **Administrar**, la API ya está activa en el proyecto seleccionado. [Ficha de Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) · [Guía de habilitación](https://developers.google.com/workspace/guides/enable-apis)

## 3. Configura Google Auth Platform

Abre **Google Auth Platform** y pulsa **Comenzar**. Introduce el nombre que reconocerás en la pantalla de autorización, por ejemplo **Importador de cotizaciones**. Selecciona el correo de asistencia. El asistente también te pedirá un correo de contacto para los avisos de Google. Si aparece primero la pantalla **Público**, elige la opción del paso siguiente y completa después los datos de contacto. [Google Auth Platform](https://console.cloud.google.com/auth/overview) · [Configuración del consentimiento](https://developers.google.com/workspace/guides/configure-oauth-consent)

## 4. Define quién puede autorizar la aplicación

En **Público** o **Audiencia**, elige la opción que corresponda a la cuenta que contiene los mensajes.

- **Interno**. Selecciónalo si el buzón institucional y el proyecto pertenecen a la misma organización de Google Workspace. Esta es la configuración usada con la cuenta universitaria. La audiencia limita quién puede autorizar la aplicación. Desde ese buzón también puedes descargar mensajes de proveedores con direcciones externas.
- **Usuarios externos**. Para probar con un Gmail personal, selecciona esta opción y deja la aplicación en modo **Prueba**. Cuando termines el asistente, abre **Público → Usuarios de prueba**, pulsa **Agregar usuarios**, introduce la dirección del buzón que vas a leer y guarda el cambio.

Completa la configuración y acepta las condiciones que muestre Google. En **Acceso a los datos**, si necesitas declarar los permisos de la aplicación, agrega únicamente `https://www.googleapis.com/auth/gmail.readonly`. [Guía de audiencia y usuarios de prueba](https://developers.google.com/workspace/guides/configure-oauth-consent)

## 5. Descarga el cliente OAuth de escritorio

En Google Auth Platform abre **Clientes → Crear cliente**. Selecciona **Aplicación de escritorio**, asigna un nombre como **Descargador local** y pulsa **Crear**. Descarga el JSON desde el diálogo de creación, renómbralo `credentials.json` y colócalo junto a `descargar_correos.py`.

Este archivo identifica la aplicación que abrirá el consentimiento en tu navegador. Una API key identifica solicitudes de acceso a datos públicos. Las credenciales de una cuenta de servicio corresponden a otra identidad y otro flujo de autorización. Mantén el JSON del cliente fuera del control de versiones. [Clientes de Google Auth Platform](https://console.cloud.google.com/auth/clients) · [Guía de credenciales](https://developers.google.com/workspace/guides/create-credentials)

## 6. Prepara el entorno y ejecuta el programa

Usa Python 3.11 o posterior con OpenSSL 1.1.1 o posterior. Comprueba el intérprete antes de crear el entorno. En macOS puedes instalar Python desde python.org. En Linux usa el Python de tu distribución con el módulo `venv` (en Debian o Ubuntu, instala `python3-venv` para el Python predeterminado). Abre una terminal en la raíz del repositorio. [Python para macOS](https://www.python.org/downloads/macos/)

```sh
python3 -c 'import sys, ssl; print(sys.version); print(ssl.OPENSSL_VERSION)'
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

En macOS o Linux con navegador local, inicia el programa con `python descargar_correos.py`. Cuando abras otra ventana de Terminal, vuelve a la raíz, activa el entorno con `source .venv/bin/activate` y ejecuta de nuevo `python descargar_correos.py`.

### Servidor Linux sin navegador

Coloca el script, `requirements.txt` y tu `credentials.json` en una carpeta privada del servidor, por ejemplo `~/descargador`. Crea el entorno virtual **en Linux** con los comandos anteriores. En tu Mac, abre una sesión SSH con reenvío de puerto. Sustituye el destino del ejemplo por tu cuenta y tu servidor.

```sh
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 cuenta@servidor.example.org
```

Dentro de esa sesión, ejecuta lo siguiente. Ajusta la carpeta y la zona horaria según corresponda.

```sh
cd ~/descargador
source .venv/bin/activate
TZ=America/Puerto_Rico python descargar_correos.py --puerto-ssh 8765
```

Introduce el remitente y las fechas. Abre **en el navegador de tu Mac** la URL que imprime el programa y deja abierta la sesión SSH. Tras autorizar el buzón, el navegador vuelve a `127.0.0.1:8765` y SSH entrega la respuesta al proceso en Linux. Los correos quedan en `descargas/` **en el servidor**. Solo se necesita el acceso SSH habitual. Si el puerto está ocupado, elige otro y cambia las dos apariciones de `8765` en SSH y el valor de `--puerto-ssh`. Repite la autorización en cada ejecución. [OAuth para aplicaciones de escritorio y redirección local](https://developers.google.com/identity/protocols/oauth2/native-app#redirect-uri_loopback)

## 7. Autoriza el buzón y descarga los mensajes

Introduce la dirección del remitente y ambas fechas. Puedes repetir la fecha para descargar un solo día. El intervalo abarca desde la medianoche inicial hasta el comienzo del día posterior a la fecha final, según la zona horaria del equipo que ejecuta el script. Para seleccionar mensajes se usa la fecha interna de Gmail, que normalmente corresponde a la recepción. En el archivo se conserva la fecha del encabezado si tiene zona horaria. [Búsquedas en la API de Gmail](https://developers.google.com/workspace/gmail/api/guides/filtering) · [Fecha interna del mensaje](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages)

Cuando se abra el navegador, selecciona la cuenta cuyo buzón quieres leer. Revisa el nombre de la aplicación y concede el permiso de lectura. Google concede acceso de lectura al buzón completo. El programa aplica los filtros de remitente y fechas en la búsqueda, incluye Spam y Papelera y comprueba la dirección del encabezado **From**. El token solo vive en memoria durante la ejecución. Para cambiar de cuenta, vuelve a ejecutar el programa y elige el otro buzón en el navegador. [Autorización de escritorio con Gmail](https://developers.google.com/workspace/gmail/api/quickstart/python)

Los archivos quedan bajo `descargas/`, junto al script. El índice identifica cada mensaje por cuenta e ID de Gmail. Si repites una búsqueda o interrumpes una descarga, ejecuta de nuevo el mismo intervalo. El programa recupera las escrituras pendientes y conserva los UUID ya asignados a los mensajes completos. Si detecta un índice dañado, se detiene y conserva el original. Las rutas del índice son relativas a `descargas/`.

## 8. Ejemplo de ejecución

```text
$ python descargar_correos.py
Dirección exacta del remitente: ventas@example.org
Fecha inicial (AAAA-MM-DD): 2026-04-07
Fecha final (AAAA-MM-DD): 2026-04-07
Autoriza en el navegador la cuenta cuyo buzón quieres leer.
Buzón autorizado: compras@example.edu
Remitente buscado: ventas@example.org
Descargados: 1 | Ya existían: 0 | Fallidos: 0
Salida: /Users/ejemplo/descargador/descargas
```

**Archivos generados**

```text
descargas/
├── indice.json
└── d9428888-122b-4c26-98bb-ea24464b28de/
    ├── correo.txt
    └── adjuntos/
        └── propuesta.pdf
```

**correo.txt**

```text
Asunto: Cotización de abril
Remitente: Ventas <ventas@example.org>
Destinatarios: compras@example.edu
Copia: archivo@example.edu
Fecha: 2026-04-07T10:30:00-04:00

Buenos días,

Adjuntamos la propuesta solicitada.
```

**indice.json**

```json
{
  "d9428888-122b-4c26-98bb-ea24464b28de": {
    "cuenta": "compras@example.edu",
    "id_gmail": "18f1a2b3c4d5e6f0",
    "remitente": "Ventas <ventas@example.org>",
    "asunto": "Cotización de abril",
    "fecha": "2026-04-07T10:30:00-04:00",
    "correo": "d9428888-122b-4c26-98bb-ea24464b28de/correo.txt",
    "adjuntos": [
      "d9428888-122b-4c26-98bb-ea24464b28de/adjuntos/propuesta.pdf"
    ]
  }
}
```


## Solución de problemas

### «El tamaño recibido no coincide con el indicado por Gmail»

Si ves `Buzón autorizado` seguido de este error, la autorización terminó correctamente. La versión anterior comparaba la longitud de cada parte decodificada con el tamaño declarado por Gmail. Una diferencia en el cuerpo o en un adjunto hacía fallar el mensaje entero. Ese aviso por sí solo no identifica la parte afectada ni demuestra que el adjunto estuviera dañado.

Usa la versión actual de `descargar_correos.py` y repite la consulta con la misma cuenta, remitente y fechas. El script solicita el mensaje completo en formato `raw` y decodifica localmente sus partes MIME. Los mensajes fallidos quedan fuera del índice y se vuelven a intentar. Conserva `descargas/`, `indice.json` y `credentials.json`. Al terminar, comprueba el contador de fallidos y abre un adjunto. [Formatos de mensajes de Gmail](https://developers.google.com/workspace/gmail/api/reference/rest/v1/Format)

### Avisos de Python 3.9, LibreSSL y pip

`Successfully installed` indica que terminó la instalación. El aviso sobre pip indica que hay una versión más reciente. Los avisos `FutureWarning` de Google y `NotOpenSSLWarning` de urllib3 identifican un entorno antiguo. En la ejecución descrita, el programa llegó a autorizar el buzón y el fallo de tamaño ocurrió después.

Para renovar un entorno creado con Python 3.9, instala un intérprete compatible y crea un entorno nuevo. Por ejemplo, si instalaste Python 3.12, ejecuta desde la raíz:

```sh
python3.12 -c 'import sys, ssl; print(sys.version); print(ssl.OPENSSL_VERSION)'
python3.12 -m venv .venv-312
source .venv-312/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Usa ese entorno en las próximas ejecuciones. Actualizar pip dentro del entorno antiguo conserva su versión de Python y su biblioteca TLS.
