# Launcher de Juegos

Programa de escritorio (Windows) de código abierto (licencia MIT) para lanzar tus juegos desde una
cuadrícula de carátulas. Al pasar el mouse sobre un juego se reproduce su video de vista previa y la
tarjeta se ensancha para mostrarlo completo, sin cortes.

## Compilar el .exe

**Opción A – en tu PC:** instala Python 3.11–3.13 (marca *Add Python to PATH*) y haz doble clic en
`Compilar.bat`. El programa queda en `release\LauncherJuegos.exe`. La carpeta `release` **no se borra**:
tus juegos, carátulas, videos y ajustes se conservan.

**Opción B – en la nube (sin instalar nada):** sube esta carpeta a un repositorio de GitHub; la pestaña
*Actions* compila el `.exe` y lo deja para descargar (`.github/workflows/build.yml`).

## Usar el programa

Junto a `LauncherJuegos.exe` el programa crea tres carpetas:

| Carpeta | Qué va dentro |
|---|---|
| `Juegos/` | Los accesos directos (`.lnk`, `.url`, `.exe`, `.bat`) |
| `Caratulas/` | Las imágenes (`.jpg`, `.png`, `.webp`) |
| `Videos/` | Los videos de vista previa (`.mp4`, `.webm`) |

Cada carátula y video lleva **el mismo nombre** que su acceso directo:

```
Juegos/Celeste.lnk      Caratulas/Celeste.jpg      Videos/Celeste.mp4
```

También puedes cambiar la carátula o el video desde el programa: botón **⋮** de cada juego (o clic derecho).
Si tenías carátulas y videos mezclados dentro de `Juegos/`, al abrir el programa se mueven solos a
`Caratulas/` y `Videos/`.

Arriba están el buscador, las pestañas *Todos / Favoritos* y el selector **Ordenar** (nombre, último jugado,
favoritos primero). El botón **⚙** abre los ajustes: carpeta de juegos, color de fondo (5 opciones), ancho y
alto de carátulas, formato, separación, bordes, retraso/sonido/volumen del video, cerrar al abrir un juego y
pantalla completa.

## Control con mando

Funciona con mandos estándar (Xbox, PlayStation, Switch Pro): cruceta o palanca para moverse, **A** abre el
juego, **B** vuelve atrás, **X** marca favorito, **Y** abre un teclado en pantalla para buscar, **LB/RB** cambian
entre *Todos* y *Favoritos* y **Start** abre los Ajustes. También se puede navegar por las ventanas.

## Actualizaciones

El programa trae un botón **⬆ Actualizar** (aparece solo cuando hay una versión nueva) y, en Ajustes,
«Buscar actualizaciones» y la casilla «Recibir versiones beta». Las versiones se publican como *Releases*
de GitHub; el programa descarga el `.exe` nuevo, comprueba que llegó completo y se reinicia solo.
Los juegos, carátulas, videos y ajustes no se tocan.

Para configurarlo (una sola vez) escribe tu repositorio en `launcher.py` (`GITHUB_REPO = "usuario/repositorio"`)
y sigue `GUIA_ACTUALIZACIONES.txt`. Las etiquetas `v1.1.0` son versiones estables; `v1.2.0-beta.1`, betas.

## Estructura del código

| Archivo | Qué hace |
|---|---|
| `launcher.py` | Programa principal: ventana, escaneo de carpetas, abrir juegos, guardar ajustes |
| `web/index.html` | Estructura de la interfaz |
| `web/estilo.css` | Aspecto visual |
| `web/app.js` | Comportamiento (tarjetas, video al pasar el mouse, ajustes) |
| `web/mando.js` | Control con mando (navegación, teclado en pantalla) |
| `config.json` | Ajustes del usuario (se crea solo) |
| `Compilar.bat` | Genera el `.exe` con PyInstaller |
| `Ejecutar desde codigo.bat` | Ejecuta el programa sin compilar (para probar cambios) |

Si dejas una carpeta `web/` junto al `.exe`, el programa usa esa interfaz en vez de la incluida, así
puedes retocar el diseño sin recompilar (los cambios en `launcher.py` sí requieren recompilar).

## Tecnología

Python 3 + [pywebview](https://pywebview.flowrl.com/) (ventana nativa con WebView2) + HTML/CSS/JS.
Empaquetado con [PyInstaller](https://pyinstaller.org/).
