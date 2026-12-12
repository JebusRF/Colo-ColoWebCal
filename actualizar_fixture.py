from icalendar import Calendar, Event
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections import defaultdict

import requests


# ==========================================
# CONFIGURACION GENERAL
# ==========================================

TEAM_ID = 2688

ARCHIVO_ICS = Path("docs/colocolo.ics")

WEB_URL = "https://jebusrf.github.io/Colo-ColoWebCal/"

API_BASE = (
    "https://sports.core.api.espn.com/v2/"
    "sports/soccer/leagues"
)

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

TORNEOS = {
    "chi.1": "Primera División de Chile",
    "chi.copa_chi": "Copa Chile",
    "chi.super_cup": "Supercopa de Chile",
    "conmebol.libertadores": "CONMEBOL Libertadores",
    "conmebol.sudamericana": "CONMEBOL Sudamericana",
    "fifa.friendly": "Amistoso"
}


# ==========================================
# TEMPORADAS AUTOMATICAS
# ==========================================

def obtener_temporadas():

    anio_actual = datetime.now(
        timezone.utc
    ).year

    temporadas = [
        anio_actual - 1,
        anio_actual,
        anio_actual + 1
    ]

    print("TEMPORADAS A CONSULTAR:", temporadas)

    return temporadas


# ==========================================
# CONSULTAR ESPN
# ==========================================

def consultar_api(url):

    url = url.replace("http://", "https://")

    respuesta = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )

    respuesta.raise_for_status()

    return respuesta.json()


# ==========================================
# OBTENER EVENTOS POR TORNEO Y TEMPORADA
# ==========================================

def obtener_eventos_torneo(torneo, temporada):

    eventos = []
    pagina = 1

    while True:

        url = (
            f"{API_BASE}/{torneo}/"
            f"seasons/{temporada}/"
            f"teams/{TEAM_ID}/events"
        )

        try:

            respuesta = requests.get(
                url,
                params={"page": pagina},
                headers=HEADERS,
                timeout=30
            )

            # Temporada o equipo no disponible
            if respuesta.status_code in (400, 404):
                return []

            respuesta.raise_for_status()

            datos = respuesta.json()

            items = datos.get("items", [])

            for item in items:

                referencia = item.get("$ref")

                if referencia:
                    eventos.append(referencia)

            total_paginas = datos.get(
                "pageCount", 0
            )

            if pagina >= total_paginas:
                break

            pagina += 1

        except requests.RequestException as error:

            raise RuntimeError(
                f"Error consultando {torneo} "
                f"temporada {temporada}, "
                f"pagina {pagina}: {error}"
            ) from error

    return eventos


# ==========================================
# UNIFICAR TODOS LOS EVENTOS
# ==========================================

def obtener_eventos():

    eventos_unicos = {}

    temporadas = obtener_temporadas()

    resumen = defaultdict(int)

    errores = []

    consultas_correctas = 0

    for temporada in temporadas:

        print(f"\nTEMPORADA {temporada}")

        for torneo, nombre in TORNEOS.items():

            try:

                referencias = obtener_eventos_torneo(
                    torneo,
                    temporada
                )

                consultas_correctas += 1

                resumen[(temporada, torneo)] = len(
                    referencias
                )

                print(
                    f"{nombre}: "
                    f"{len(referencias)} eventos"
                )

                for referencia in referencias:

                    # Extraer ID para evitar duplicados
                    ruta = referencia.split("?")[0]

                    evento_id = ruta.rstrip("/").split("/")[-1]

                    if evento_id not in eventos_unicos:

                        eventos_unicos[evento_id] = {
                            "ref": referencia,
                            "torneo": torneo,
                            "temporada": temporada
                        }

            except Exception as error:

                mensaje = (
                    f"{nombre} - {temporada}: {error}"
                )

                errores.append(mensaje)

                print("ERROR:", mensaje)

    if consultas_correctas == 0:

        raise RuntimeError(
            "No fue posible consultar ESPN. "
            "Se conserva el calendario anterior."
        )

    if errores:

        raise RuntimeError(
            "Algunas consultas fallaron. "
            "Para evitar publicar un calendario "
            "incompleto, se conserva el anterior.\n"
            + "\n".join(errores)
        )

    print("\nTOTAL REFERENCIAS UNICAS:",
          len(eventos_unicos))

    return eventos_unicos


# ==========================================
# OBTENER DETALLE DEL PARTIDO
# ==========================================

def obtener_detalle_evento(url):

    return consultar_api(url)


# ==========================================
# FORMATO LOCAL VS VISITANTE
# ==========================================

def obtener_titulo(partido):

    nombre = partido.get(
        "name",
        "Partido por confirmar"
    )

    if " at " in nombre:

        visitante, local = nombre.split(
            " at ", 1
        )

        return f"{local} vs {visitante}"

    return nombre


# ==========================================
# OBTENER ESTADIO
# ==========================================

def obtener_estadio(partido):

    try:

        estadio = (
            partido["competitions"][0]
            ["venue"]["fullName"]
        )

        if estadio:
            return estadio

    except (KeyError, IndexError, TypeError):
        pass

    return "Por confirmar"


# ==========================================
# CREAR EVENTO ICALENDAR
# ==========================================

def crear_evento(partido, torneo_slug):

    fecha = partido["date"]

    inicio = datetime.fromisoformat(
        fecha.replace("Z", "+00:00")
    )

    termino = inicio + timedelta(hours=2)

    titulo = obtener_titulo(partido)

    estadio = obtener_estadio(partido)

    torneo = TORNEOS.get(
        torneo_slug,
        "Por confirmar"
    )

    uid = f"{partido['id']}@jebusrf"

    evento = Event()

    evento.add("uid", uid)

    evento.add("summary", titulo)

    evento.add("location", estadio)

    evento.add("dtstart", inicio)

    evento.add("dtend", termino)

    descripcion = "\n\n".join([
        "Club: Colo-Colo",
        f"Torneo: {torneo}",
        f"Estadio: {estadio}",
        "Fuente: ESPN Core API",
        WEB_URL
    ])

    evento.add(
        "description",
        descripcion
    )

    return evento


# ==========================================
# GENERAR CALENDARIO
# ==========================================

def crear_calendario():

    print("\nINICIANDO COLO-COLO WEBCAL V3")

    eventos_ref = obtener_eventos()

    calendario = Calendar()

    calendario.add(
        "prodid",
        "-//JebusRF Colo-Colo WebCal//"
    )

    calendario.add("version", "2.0")

    calendario.add(
        "x-wr-calname",
        "Colo-Colo WebCal"
    )

    calendario.add(
        "x-wr-caldesc",
        "Calendario automático de Colo-Colo"
    )

    total = 0

    errores = []

    for evento_id, informacion in eventos_ref.items():

        try:

            partido = obtener_detalle_evento(
                informacion["ref"]
            )

            evento = crear_evento(
                partido,
                informacion["torneo"]
            )

            calendario.add_component(evento)

            total += 1

        except Exception as error:

            mensaje = (
                f"Evento {evento_id}: {error}"
            )

            errores.append(mensaje)

            print("ERROR:", mensaje)

    # Evitar sobrescribir con calendario vacío
    if total == 0:

        raise RuntimeError(
            "No se generaron partidos. "
            "Se conserva el archivo anterior."
        )

    # Evitar publicar resultados incompletos
    if errores:

        raise RuntimeError(
            "Algunos eventos no pudieron procesarse. "
            "Se conserva el archivo anterior.\n"
            + "\n".join(errores)
        )

    # Preparar directorio
    ARCHIVO_ICS.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Generar archivo temporal
    archivo_temporal = ARCHIVO_ICS.with_suffix(
        ".ics.tmp"
    )

    archivo_temporal.write_bytes(
        calendario.to_ical()
    )

    # Verificar que el ICS sea válido
    contenido = archivo_temporal.read_bytes()

    calendario_verificado = Calendar.from_ical(
        contenido
    )

    eventos_verificados = sum(
        1
        for componente in calendario_verificado.walk()
        if componente.name == "VEVENT"
    )

    if eventos_verificados != total:

        archivo_temporal.unlink(
            missing_ok=True
        )

        raise RuntimeError(
            "La validación del ICS falló. "
            "Se conserva el archivo anterior."
        )

    # Reemplazar solo después de validar
    archivo_temporal.replace(ARCHIVO_ICS)

    print("\nCALENDARIO GENERADO CORRECTAMENTE")

    print(f"PARTIDOS GENERADOS: {total}")

    print(f"ARCHIVO: {ARCHIVO_ICS}")

    print("COLO-COLO WEBCAL V3 OPERATIVO")


# ==========================================
# EJECUCION PRINCIPAL
# ==========================================

if __name__ == "__main__":

    crear_calendario()
