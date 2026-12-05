"""Descarga local de mensajes de Gmail. Ejecuta este archivo desde la consola."""

import argparse
import base64
import fcntl
import json
import os
import re
import shutil
import sys
import uuid
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from email import policy
from email.errors import (CloseBoundaryNotFoundDefect, HeaderParseError, InvalidBase64CharactersDefect,
                          InvalidBase64LengthDefect, InvalidBase64PaddingDefect,
                          MultipartInvariantViolationDefect, StartBoundaryNotFoundDefect)
from email.headerregistry import Address
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
PERMISO = "https://www.googleapis.com/auth/gmail.readonly"


def pedir_remitente():
    while True:
        valor = input("Dirección exacta del remitente: ").strip()
        try:
            direccion = Address(addr_spec=valor)
            if (not direccion.domain or not direccion.username or valor != direccion.addr_spec
                    or any(c.isspace() or c in '"\\' for c in valor)):
                raise ValueError
            return valor
        except (ValueError, HeaderParseError, IndexError):
            print("Escribe una sola dirección, por ejemplo ventas@example.org, sin nombre visible.")


def pedir_fecha(etiqueta, minima=None):
    while True:
        try:
            valor = input(f"{etiqueta} (AAAA-MM-DD): ").strip()
            dia = date.fromisoformat(valor)
            if dia.isoformat() != valor or dia == date.max:
                raise ValueError
        except ValueError:
            print("Escribe una fecha válida con el formato AAAA-MM-DD.")
            continue
        if minima and dia < minima:
            print("La fecha final debe ser igual o posterior a la inicial.")
            continue
        return dia


def limites(inicio, fin):
    # Cada medianoche se convierte por separado para respetar los cambios de hora.
    return tuple(int(datetime.combine(dia, time.min).timestamp())
                 for dia in (inicio, fin + timedelta(days=1)))


def conectar(puerto_ssh=None):
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    archivo = RAIZ / "credentials.json"
    if not archivo.is_file():
        raise ValueError("Coloca credentials.json junto al script.")
    config = json.loads(archivo.read_text(encoding="utf-8"))
    if "installed" not in config:
        raise ValueError("Descarga el JSON de un cliente OAuth de tipo Aplicación de escritorio.")
    flujo = InstalledAppFlow.from_client_config(config, [PERMISO])
    print("Autoriza en el navegador la cuenta cuyo buzón quieres leer.")
    cred = flujo.run_local_server(host="127.0.0.1", port=puerto_ssh or 0,
                                  open_browser=puerto_ssh is None, access_type="offline", prompt="select_account consent",
                                  authorization_prompt_message="Abre esta dirección si hace falta: {url}",
                                  success_message="Autorización completada. Vuelve a la consola.")
    return build("gmail", "v1", credentials=cred, cache_discovery=False)


class TextoHTML(HTMLParser):
    bloques = set("p div br li tr h1 h2 h3 h4 h5 h6 section article blockquote hr pre".split())

    def __init__(self):
        super().__init__()
        self.fragmentos = []
        self.oculto = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"head", "script", "style"}:
            self.oculto += 1
        elif not self.oculto and tag in self.bloques:
            self.fragmentos.append("\n\n" if tag == "p" else "\n")

    def handle_endtag(self, tag):
        if tag in {"head", "script", "style"}:
            self.oculto = max(0, self.oculto - 1)
        elif not self.oculto and tag in self.bloques:
            self.fragmentos.append("\n")
        elif tag in {"td", "th"}:
            self.fragmentos.append(" ")

    def handle_data(self, data):
        if not self.oculto:
            self.fragmentos.append(re.sub(r"\s+", " ", data))

    def texto(self):
        texto = re.sub(r" *\n *", "\n", "".join(self.fragmentos))
        return re.sub(r"\n{3,}", "\n\n", texto).strip()


def contenido(parte):
    datos = parte.get_payload(decode=True)
    if datos is None and parte.get_content_maintype() == "message":
        # El parser representa un mensaje adjunto como una lista de mensajes.
        interno, = parte.get_payload()
        if parte.get("Content-Transfer-Encoding", "").strip().lower() == "base64":
            return base64.b64decode("".join(interno.get_payload().split()), validate=True)
        return interno.as_bytes(policy=policy.SMTP)
    if datos is None or any(isinstance(d, (InvalidBase64CharactersDefect, InvalidBase64LengthDefect,
                                           InvalidBase64PaddingDefect)) for d in parte.defects):
        raise ValueError("No se pudo decodificar una parte MIME completa.")
    return datos


def guardar_adjunto(carpeta, nombre, datos):
    nombre = re.split(r"[/\\]", nombre)[-1]
    nombre = re.sub(r"[\x00-\x1f\x7f:]", "_", nombre).strip(" .") or "adjunto"
    base = Path(nombre)
    for numero in range(1, sys.maxsize):
        sufijo = "" if numero == 1 else f" ({numero})"
        extension = base.suffix[:32]
        espacio = 255 - len((sufijo + extension).encode())
        tallo = base.stem.encode()[:espacio].decode(errors="ignore")
        ruta = carpeta / (tallo + sufijo + extension)
        try:
            with ruta.open("xb") as f:
                f.write(datos)
            return ruta.name
        except FileExistsError:
            continue


def extraer(parte, carpeta, adjuntos):
    """Devuelve prioridad y texto. Visita los adjuntos de todas las alternativas."""
    tipo = parte.get_content_type()
    nombre = parte.get_filename()
    if nombre or parte.get_content_disposition() == "attachment":
        adjuntos.append(guardar_adjunto(carpeta, nombre or "adjunto", contenido(parte)))
        return 0, ""
    if parte.is_multipart():
        hijos = [extraer(p, carpeta, adjuntos) for p in parte.get_payload()]
        cuerpos = [(prioridad, texto) for prioridad, texto in hijos if texto]
        if tipo == "multipart/alternative":
            return max(cuerpos, key=lambda c: c[0], default=(0, ""))
        return max((p for p, _ in cuerpos), default=0), "\n\n".join(t for _, t in cuerpos)
    if tipo not in {"text/plain", "text/html"}:
        return 0, ""
    datos = contenido(parte)
    try:
        texto = datos.decode(parte.get_content_charset() or "utf-8", errors="replace")
    except LookupError:
        texto = datos.decode("utf-8", errors="replace")
    if tipo == "text/plain":
        return 2, texto.replace("\r\n", "\n").replace("\r", "\n")
    parser = TextoHTML()
    parser.feed(texto)
    parser.close()
    return 1, parser.texto()


def escribir_json(ruta, objeto):
    temporal = ruta.with_suffix(".tmp")
    with temporal.open("w", encoding="utf-8") as f:
        json.dump(objeto, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    temporal.replace(ruta)


def sin_repeticiones(pares):
    resultado = dict(pares)
    if len(resultado) != len(pares):
        raise ValueError("El JSON contiene claves repetidas.")
    return resultado


def validar(uid, ficha):
    if str(uuid.UUID(uid, version=4)) != uid:
        raise ValueError("UUID inválido.")
    if not all(isinstance(ficha[k], str) for k in
               ("cuenta", "id_gmail", "remitente", "asunto", "fecha")):
        raise ValueError("Metadatos inválidos.")
    if ficha["correo"] != f"{uid}/correo.txt" or not isinstance(ficha["adjuntos"], list):
        raise ValueError("Rutas inválidas.")
    for ruta in ficha["adjuntos"]:
        if ruta != f"{uid}/adjuntos/{Path(ruta).name}" or Path(ruta).name in {"", ".."}:
            raise ValueError("Ruta de adjunto inválida.")


def leer_indice(salida):
    ruta = salida / "indice.json"
    if not ruta.exists():
        escribir_json(ruta, {})
    try:
        indice = json.loads(ruta.read_text(encoding="utf-8"), object_pairs_hook=sin_repeticiones)
        if not isinstance(indice, dict):
            raise ValueError("Se esperaba un objeto JSON.")
        claves = set()
        for uid, ficha in indice.items():
            validar(uid, ficha)
            for archivo in [ficha["correo"], *ficha["adjuntos"]]:
                if not (salida / archivo).is_file():
                    raise ValueError(f"Falta el archivo registrado {archivo}.")
            clave = (ficha["cuenta"].casefold(), ficha["id_gmail"])
            if clave in claves:
                raise ValueError("Mensaje duplicado.")
            claves.add(clave)
        return indice
    except (TypeError, KeyError, ValueError) as error:
        raise ValueError(f"Índice dañado en {ruta}. Se conserva el original: {error}") from error


@contextmanager
def bloquear(salida):
    salida.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(salida, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def completar(salida, indice):
    # El registro temporal solo existe cuando todos los archivos están escritos.
    etapa = salida / ".en-curso"
    registro = etapa / "registro.json"
    if registro.exists():
        uid, ficha = json.loads(registro.read_text(encoding="utf-8"))
        validar(uid, ficha)
        if (etapa / "archivos").exists():
            (etapa / "archivos").rename(salida / uid)
        if not all((salida / p).is_file() for p in [ficha["correo"], *ficha["adjuntos"]]):
            raise ValueError("Faltan archivos de la descarga pendiente.")
        indice[uid] = ficha
        escribir_json(salida / "indice.json", indice)
    if etapa.exists():
        shutil.rmtree(etapa)


def preparar(mensaje, cuenta, cab, salida):
    uid = str(uuid.uuid4())
    etapa = salida / ".en-curso"
    archivos = etapa / "archivos"
    carpeta = archivos / "adjuntos"
    carpeta.mkdir(parents=True)
    adjuntos = []
    _, cuerpo = extraer(cab, carpeta, adjuntos)
    asunto = str(cab.get("Subject", ""))
    de = str(cab.get("From", ""))
    try:
        fecha = parsedate_to_datetime(cab["Date"])
        if fecha.tzinfo is None:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        fecha = datetime.fromtimestamp(int(mensaje["internalDate"]) / 1000).astimezone()
    fecha = fecha.isoformat()
    para = ", ".join(cab.get_all("To", []))
    lineas = [f"Asunto: {asunto}", f"Remitente: {de}", f"Destinatarios: {para}"]
    if cab["Cc"]:
        lineas.append("Copia: " + ", ".join(cab.get_all("Cc")))
    lineas.append(f"Fecha: {fecha}")
    (archivos / "correo.txt").write_text("\n".join(lineas) + "\n\n" + cuerpo, encoding="utf-8")
    ficha = dict(cuenta=cuenta, id_gmail=mensaje["id"], remitente=de, asunto=asunto,
                 fecha=fecha, correo=f"{uid}/correo.txt",
                 adjuntos=[f"{uid}/adjuntos/{n}" for n in adjuntos])
    escribir_json(etapa / "registro.json", [uid, ficha])


def descargar(servicio, remitente, inicio, fin, salida):
    api = servicio.users().messages()
    cuenta = servicio.users().getProfile(userId="me").execute(num_retries=3)["emailAddress"]
    print(f"Buzón autorizado: {cuenta}\nRemitente buscado: {remitente}")
    desde, hasta = limites(inicio, fin)
    consulta = f'from:"{remitente}" after:{desde - 1} before:{hasta}'
    nuevos = existentes = fallidos = 0
    with bloquear(salida):
        indice = leer_indice(salida)
        completar(salida, indice)
        conocidos = {f["id_gmail"] for f in indice.values() if f["cuenta"].casefold() == cuenta.casefold()}
        pagina = None
        while True:
            try:
                lote = api.list(userId="me", q=consulta, includeSpamTrash=True, maxResults=500,
                                pageToken=pagina).execute(num_retries=3)
            except Exception:
                print(f"Resumen parcial: {nuevos} descargados, {existentes} existentes, "
                      f"{fallidos} fallidos. Salida: {salida}")
                raise
            for item in lote.get("messages", []):
                mid = item["id"]
                # Incluso un resultado conocido puede caer en el segundo de margen.
                try:
                    conocido = mid in conocidos
                    mensaje = api.get(userId="me", id=mid, format="metadata",
                                      metadataHeaders=["From"]).execute(num_retries=3)
                    if not desde * 1000 <= int(mensaje["internalDate"]) < hasta * 1000:
                        continue
                    remitentes = [h["value"] for h in mensaje["payload"].get("headers", [])
                                  if h["name"].lower() == "from"]
                    direcciones = getaddresses(remitentes)
                    if not any(d.casefold() == remitente.casefold() for _, d in direcciones):
                        continue
                    if conocido:
                        existentes += 1
                        continue
                    original = api.get(userId="me", id=mid, format="raw", fields="raw").execute(num_retries=3)
                    datos = original["raw"]
                    if not datos:
                        raise ValueError("Gmail devolvió un mensaje vacío.")
                    bruto = base64.b64decode(datos + "=" * (-len(datos) % 4), altchars=b"-_", validate=True)
                    cab = BytesParser(policy=policy.default).parsebytes(bruto)
                    if any(isinstance(d, (StartBoundaryNotFoundDefect, CloseBoundaryNotFoundDefect,
                                          MultipartInvariantViolationDefect))
                           for p in cab.walk() for d in p.defects):
                        raise ValueError("La estructura MIME del mensaje está dañada.")
                    preparar(mensaje, cuenta, cab, salida)
                except Exception as error:
                    print(f"Falló el mensaje {mid}: {error}", file=sys.stderr)
                    etapa = salida / ".en-curso"
                    if etapa.exists():
                        shutil.rmtree(etapa)
                    fallidos += 1
                    continue
                completar(salida, indice)
                conocidos.add(mid)
                nuevos += 1
            pagina = lote.get("nextPageToken")
            if not pagina:
                break
    if nuevos == existentes == fallidos == 0:
        print("No hay coincidencias.")
    print(f"Descargados: {nuevos} | Ya existían: {existentes} | Fallidos: {fallidos}\nSalida: {salida}")
    return nuevos, existentes, fallidos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--puerto-ssh", type=int, metavar="PUERTO",
                        help="Recibe OAuth en el puerto local del túnel SSH y muestra la URL.")
    puerto = parser.parse_args().puerto_ssh
    if puerto is not None and not 1 <= puerto <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535.")
    remitente = pedir_remitente()
    inicio = pedir_fecha("Fecha inicial")
    fin = pedir_fecha("Fecha final", inicio)
    _, _, fallidos = descargar(conectar(puerto), remitente, inicio, fin, RAIZ / "descargas")
    return int(bool(fallidos))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nEjecución interrumpida. Puedes repetir la consulta.")
    except Exception as exc:
        sys.exit(f"Error: {exc}")
