"""
actualizar.py — arma los datos del tablero de la mañana.

Lo corre GitHub Actions cada ciertos minutos. Hace esto:
  1. Lee tu configuración (horario, exámenes, notas...) del secret CONFIG_JSON.
  2. Descarga tus calendarios de D2L y Outlook (links .ics guardados como secrets).
  3. Consulta el clima (Open-Meteo, gratis y sin clave) y el tráfico (TomTom).
  4. Junta todo en un JSON, lo cifra con tu CLAVE y lo guarda en sitio/datos.enc.

La página (sitio/index.html) descarga datos.enc y lo descifra en la tele usando
la clave que va después del # en la dirección. Así, aunque la página sea pública,
nadie puede leer tus datos sin la clave.
"""
import base64, json, os, re, sys, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

QUITO = timezone(timedelta(hours=-5))


def bajar(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "tablero-manana/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---------- Calendarios (.ics) ----------
def leer_ics(texto):
    """Lector mínimo de iCalendar: devuelve una lista de eventos (dict)."""
    texto = re.sub(r"\r?\n[ \t]", "", texto)  # une líneas partidas
    eventos = []
    for bloque in texto.split("BEGIN:VEVENT")[1:]:
        bloque = bloque.split("END:VEVENT")[0]
        ev = {}
        for linea in bloque.splitlines():
            if ":" not in linea:
                continue
            clave, valor = linea.split(":", 1)
            nombre, *params = clave.split(";")
            ev[nombre] = valor
            if params:
                ev[nombre + "_params"] = ";".join(params)
        eventos.append(ev)
    return eventos


def fecha_ics(valor, params=""):
    """Convierte DTSTART de .ics a datetime con zona horaria."""
    valor = valor.strip()
    if re.fullmatch(r"\d{8}", valor):  # evento de todo el día
        return datetime.strptime(valor, "%Y%m%d").replace(tzinfo=QUITO), True
    if valor.endswith("Z"):
        return datetime.strptime(valor, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc), False
    # Hora "local" con TZID (Outlook usa la zona de Quito/Bogotá/Lima, todas UTC-5)
    return datetime.strptime(valor[:15], "%Y%m%dT%H%M%S").replace(tzinfo=QUITO), False


def limpiar(txt):
    return txt.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").strip()


def tareas_d2l(url, cfg, ahora):
    nrc_a_materia = cfg["nrc"]
    hechos = {h.lower() for h in cfg.get("hechos", [])}
    salida = []
    for ev in leer_ics(bajar(url)):
        titulo = limpiar(ev.get("SUMMARY", ""))
        titulo = re.sub(r"\s*-\s*Vencimiento$", "", titulo).strip()
        if sum(ch.isupper() for ch in titulo) > 0.6 * sum(ch.isalpha() for ch in titulo):
            titulo = titulo.capitalize()  # "TRABAJO FINAL" -> "Trabajo final"
        if not titulo or titulo.lower() in hechos:
            continue
        cuando, _ = fecha_ics(ev.get("DTSTART", ""), ev.get("DTSTART_params", ""))
        if cuando < ahora - timedelta(hours=1) or cuando > ahora + timedelta(days=21):
            continue
        m = re.search(r"\.(\d{4})\s*-", ev.get("LOCATION", ""))
        materia = nrc_a_materia.get(m.group(1)) if m else None
        if not materia:
            continue
        tipo = "prueba" if re.match(r"(?i)prueba|quiz", titulo) else "deber"
        salida.append({"t": titulo[:1].upper() + titulo[1:], "c": materia,
                       "due": cuando.astimezone(timezone.utc).isoformat(), "tipo": tipo})
    salida.sort(key=lambda x: x["due"])
    return salida


def agenda_outlook(url, ahora):
    hoy = ahora.astimezone(QUITO).date()
    salida = []
    for ev in leer_ics(bajar(url)):
        if "RRULE" in ev:  # eventos repetidos: se omiten en esta versión simple
            continue
        inicio, todo_el_dia = fecha_ics(ev.get("DTSTART", ""), ev.get("DTSTART_params", ""))
        if inicio.astimezone(QUITO).date() != hoy:
            continue
        salida.append({"t": limpiar(ev.get("SUMMARY", "(sin título)")),
                       "inicio": inicio.astimezone(timezone.utc).isoformat(),
                       "todoElDia": todo_el_dia})
    salida.sort(key=lambda x: x["inicio"])
    return salida


# ---------- Clima (Open-Meteo, sin clave) ----------
CLIMA = {0: "Despejado", 1: "Casi despejado", 2: "Parcialmente nublado", 3: "Nublado",
         45: "Neblina", 48: "Neblina", 51: "Llovizna", 53: "Llovizna", 55: "Llovizna",
         61: "Lluvia ligera", 63: "Lluvia", 65: "Lluvia fuerte", 80: "Chubascos",
         81: "Chubascos", 82: "Chubascos fuertes", 95: "Tormenta", 96: "Tormenta", 99: "Tormenta"}


def clima(lat, lon):
    q = urllib.parse.urlencode({"latitude": lat, "longitude": lon,
                                "current": "temperature_2m,weather_code",
                                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                                "timezone": "America/Guayaquil", "forecast_days": 1})
    d = json.loads(bajar("https://api.open-meteo.com/v1/forecast?" + q))
    return {"temp": round(d["current"]["temperature_2m"]),
            "desc": CLIMA.get(d["current"]["weather_code"], "—"),
            "max": round(d["daily"]["temperature_2m_max"][0]),
            "min": round(d["daily"]["temperature_2m_min"][0]),
            "lluvia": d["daily"]["precipitation_probability_max"][0]}


# ---------- Tráfico (TomTom) ----------
def trafico(origen, destino, clave):
    url = (f"https://api.tomtom.com/routing/1/calculateRoute/{origen}:{destino}/json?"
           + urllib.parse.urlencode({"key": clave, "traffic": "true", "travelMode": "car"}))
    s = json.loads(bajar(url))["routes"][0]["summary"]
    return {"min": round(s["travelTimeInSeconds"] / 60),
            "retraso": round(s.get("trafficDelayInSeconds", 0) / 60)}


# ---------- Cifrado ----------
def cifrar(datos, clave_b64):
    clave = base64.urlsafe_b64decode(clave_b64 + "=" * (-len(clave_b64) % 4))
    nonce = os.urandom(12)
    cifrado = AESGCM(clave).encrypt(nonce, json.dumps(datos, ensure_ascii=False).encode(), None)
    return base64.b64encode(nonce + cifrado).decode()


def intentar(nombre, funcion, errores):
    try:
        return funcion()
    except Exception as e:  # si algo falla, el resto del tablero sigue funcionando
        errores.append(f"{nombre}: {type(e).__name__}")
        print(f"[aviso] {nombre} falló: {e}", file=sys.stderr)
        return None


def main():
    s = os.environ
    cfg = json.loads(s["CONFIG_JSON"])
    ahora = datetime.now(timezone.utc)
    errores = []
    datos = {
        "actualizado": ahora.isoformat(),
        "config": {k: cfg[k] for k in ("nombre", "materias", "prioridad", "horario", "finClases",
                                        "trayecto", "examenes", "temas", "notas") if k in cfg},
        "tareas": intentar("D2L", lambda: tareas_d2l(s["D2L_ICS"], cfg, ahora), errores) or [],
        "agenda": (intentar("Outlook", lambda: agenda_outlook(s["OUTLOOK_ICS"], ahora), errores) or [])
                  if s.get("OUTLOOK_ICS") else [],
        "clima": intentar("Clima", lambda: clima(*s["ORIGEN"].split(",")), errores),
        "trafico": intentar("Tráfico", lambda: trafico(s["ORIGEN"], s["DESTINO"], s["TOMTOM_KEY"]), errores)
                   if s.get("TOMTOM_KEY") else None,
    }
    datos["errores"] = errores
    os.makedirs("sitio", exist_ok=True)
    with open("sitio/datos.enc", "w") as f:
        f.write(cifrar(datos, s["CLAVE"]))
    print(f"Listo: {len(datos['tareas'])} entregas, {len(datos['agenda'])} eventos hoy, errores: {errores or 'ninguno'}")


if __name__ == "__main__":
    main()
