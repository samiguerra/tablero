# Tablero de la mañana

Mi tablero para la tele: deberes de D2L, exámenes, notas, mi agenda de Outlook,
el clima y cuánto me falta para salir a la U (con tráfico en vivo).

## Cómo funciona

```
GitHub Actions (cada 10 min en la mañana, cada hora el resto del día)
   └─ actualizar.py
        ├─ lee D2L y Outlook (.ics)      ← secrets D2L_ICS, OUTLOOK_ICS
        ├─ clima (Open-Meteo, gratis)
        ├─ tráfico (TomTom)              ← secret TOMTOM_KEY
        ├─ mi horario, exámenes y notas  ← secret CONFIG_JSON
        └─ cifra todo en sitio/datos.enc ← secret CLAVE
   └─ publica la carpeta sitio/ en GitHub Pages

La tele abre:  https://<usuario>.github.io/tablero/#k=<CLAVE>
La página descarga datos.enc y lo descifra con la clave que va después del #.
(El # nunca se envía a internet, así que la clave solo vive en la tele.)
```

## Archivos

- `sitio/index.html`: el tablero (diseño + lógica de la pantalla).
- `actualizar.py`: arma y cifra los datos.
- `.github/workflows/tablero.yml`: cuándo se corre todo.

## Cambiar algo

- **Horario, exámenes, notas, temas, cosas ya hechas** → editar el secret `CONFIG_JSON`.
- **Correrlo ya** → pestaña *Actions* → *Actualizar tablero* → *Run workflow*.
