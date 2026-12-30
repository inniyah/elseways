# autorig

> Guía completa en inglés (conceptos, funcionamiento, API, visor y editor): **GUIDE.md**.
> Integración en un juego con la API (cargar, riggear, modificar, guardar, posar,
> interpolar y mezclar animaciones, GPU, exportar): **INTEGRATION.md**.
>
> Licencia del código: **MIT** (`LICENSE`). Los datos incluidos tienen sus propias
> licencias (plantillas de Pinocchio LGPL-2.1, recursos de Quaternius CC0,
> modelos de prueba con la suya): ver `LICENSES.md`.
>
> El código (comentarios, docstrings y mensajes) está en inglés. La interfaz del
> visor y del lanzador está internacionalizada (inglés y español): idioma del
> sistema por defecto, o `--lang es` / `--lang en`, o la variable `AUTORIG_LANG`,
> o el selector "Idioma" del visor.
>
> Desde el 15-11-2026 los nombres de ficheros y carpetas están en inglés:
> `run.py` (antes `probar.py`; órdenes `viewer`, `tests` y `rig`), `models/`,
> `animations/` (`in_place/`, `root_motion/`, `index.json`), `images/`,
> `templates_lgpl/`, los ejemplos (`wave_human.yaml`, `trot_quad.yaml`…) y
> los modelos de Quaternius (`superhero_male`, `superhero_female`,
> `mannequin`).


Rigging automático de personajes (bípedos, cuadrúpedos…) según el método de
Baran y Popović (2007), implementado desde cero a partir de la especificación
funcional de sala limpia. El núcleo solo depende de NumPy.

## Estado

| Etapa | Estado |
|---|---|
| Carga OBJ, soldadura de vértices (costuras UV), diagnóstico, normalización | hecho |
| Campo de distancia con signo (winding number generalizado), gradiente, visibilidad | hecho |
| Superficie medial, esferas, grafo, caminos mínimos | hecho |
| Plantillas, esqueleto reducido, penalizaciones, búsqueda A*, división de cadenas | hecho |
| Refinamiento continuo | hecho |
| Pesos por difusión de calor | hecho |
| Salida rig.yaml + weights.npz, deformación LBS | hecho |
| Campo de distancia adaptativo (octree, como el paper) | hecho |
| Ejes de articulación (bind frames) y matrices inverse bind | hecho |
| Transferencia de animaciones BVH entre esqueletos distintos | hecho |
| Animación por keyframes con cuaterniones (slerp / squad) | hecho |
| Validación contra el programa de referencia (caja negra) | 10/14 pares válidos cumplen (RESULTADOS_VALIDACION.md) |

## Uso

```bash
python -m autorig personaje.obj templates/human.yaml salida/personaje
# → salida/personaje.yaml (legible) y salida/personaje_weights.npz (para el juego)
```

Desde Python:

```python
from autorig import load_mesh, rig_mesh
from autorig.skeleton import load_template      # adaptador YAML (PyYAML)
rig = rig_mesh(load_mesh("personaje.obj"), load_template("templates/human.yaml"))
rig.success, rig.residual, rig.warnings         # el residuo sirve para comparar plantillas
rig.joints, rig.weights                         # coordenadas del OBJ; pesos en su numeración
rig.save("salida/personaje")
```

En el juego (solo NumPy):

```python
import numpy as np
from autorig import load_rig_npz
from autorig.deform import forward_kinematics, bone_transforms, skin_sparse, rotation
r = load_rig_npz("salida/personaje_weights.npz")
names = list(r["names"])
pose = {names.index("lknee"): rotation([1, 0, 0], 0.8)}          # giro local por articulación
M = forward_kinematics(r["joints"], r["parents"], pose)
v_deformados = skin_sparse(v_obj, r["influence_bones"], r["influence_weights"],
                           bone_transforms(M, r["parents"], r["bones"]))
```

Campo de distancia: por defecto `field="auto"` (octree; rejilla uniforme si la malla
tiene tantas piezas cruzadas que su superficie troceada supera 20 000 triángulos).
Búsqueda: `search_order="template"` (como la referencia) o `"dfs"`.

Comparar con salidas de referencia: `python tools/compare_reference.py DIR_REF DIR_OBJ DIR_PLANTILLAS`
(DIR_REF con una subcarpeta por versión de la referencia).

Animaciones:

```bash
python -m autorig.animate salida/personaje_weights.npz caminar.bvh salida/personaje_caminar [--delta]
# → personaje_caminar.bvh (para Blender) y personaje_caminar_anim.npz (para el juego)
```

- Emparejamiento automático, sin depender de los nombres: primero las
  ramificaciones del tronco (caderas, pecho) por posición; después los
  extremos (manos, pies, cabeza, cola) por la ramificación de la que cuelgan,
  su lado (por simetría) y su dirección de salida.
- Cadenas de distinta longitud: cada hueso toma el hueso origen que ocupa la
  misma fracción de longitud del tramo (idea de la tesis de la UPC).
- `mode="pose"` (por defecto): el destino adopta la pose del origen; corrige
  la diferencia de reposo (pose en T frente a pose en A).
  `mode="delta"` (`--delta`): el destino conserva su postura y solo recibe el
  movimiento; para especies distintas (una animación de perro en un cocodrilo).
- `_anim.npz` incluye cuaterniones locales de nodo sobre los ejes de
  articulación del rig (estilo glTF) y los giros en la convención de
  `deform.forward_kinematics`.
- Ejes de articulación: Y a lo largo del hueso hacia el hijo principal, Z hacia
  delante (o arriba si el hueso apunta hacia delante), X = Y × Z.

Keyframes (lo más directo para el juego):

```python
from autorig.keyframes import load_clip            # o Clip.from_dict(dict) sin PyYAML
from autorig.deform import forward_kinematics, bone_transforms, skin_sparse
clip = load_clip("examples/wave_human.yaml")
names = [str(n) for n in r["names"]]
height = r["joints"][:, 1].ptp()
R, root = clip.pose(names, t, height)               # t en segundos
M = forward_kinematics(r["joints"], r["parents"], R, root)
v = skin_sparse(v_obj, r["influence_bones"], r["influence_weights"],
                bone_transforms(M, r["parents"], r["bones"]))
```

- Un clip escrito para una plantilla vale para todos los modelos riggeados con
  ella: las claves van por nombre de articulación y los giros son relativos
  al reposo, alrededor de la propia articulación.
- Claves como cuaternión (`quat: [w, x, y, z]`) o eje y ángulo
  (`axis`, `angle` en grados), en ejes del modelo (`space: rest`, por
  defecto) o de la articulación (`space: local`, p. ej. torsiones).
- `interpolation: linear` (slerp) o `cubic` (Bézier esférica con tangentes
  según el tiempo real entre claves; antes squad, que supone claves
  equiespaciadas), siempre por el camino
  corto; `loop: true` para ciclos; `root_units: height` para que el
  desplazamiento de la raíz se escale con el personaje.
- Ejemplos: `examples/wave_human.yaml`, `examples/trot_quad.yaml`,
  `examples/trot_horse.yaml` (para la plantilla `horse_fetlock`, con menudillos).
- Para girar la cabeza, usar las plantillas con cuello (`human_neck`,
  `kinect_neck`): la cabeza tiene su propio hueso, que se gira desde `neck`.
  En `human` y `kinect` la cabeza no tiene hueso propio y se mueve con la raíz.
  Ejemplo: `examples/wave_looking_human.yaml`.
- En esas plantillas el cuello lleva `snap: narrowing`: tras el refinamiento se
  desliza al punto más estrecho entre hombros y cabeza, si el estrechamiento es
  claro (< 85 % del grosor a ambos lados); si no (personajes sin cuello), se
  queda donde lo pone la plantilla. El resultado se anota en `notes` del rig.
  No usar en tobillos: en modelos de pocos polígonos el mínimo cae a media
  espinilla.
- Rodillas, codos y corvejones pueden llevar `snap: bend`: si la extremidad
  está claramente doblada en la malla (≥ 15°, una quebrada de dos tramos la
  explica mucho mejor que una recta, y el vértice cae en el 25-75 % central
  del tramo), la articulación va al vértice de la curva; si no, se queda donde
  la pone la plantilla. Tampoco se mueve si el tramo tiene varias curvas para
  una sola articulación (p. ej. corvejón y menudillo del caballo). `human_neck`
  y `kinect_neck` lo llevan en rodillas y codos. Sin editar plantillas:
  `sk.with_snap(lhknee="bend")` (se aplica también al lado simétrico).
  Aviso: contra el rig hecho a mano del caballo, la primera versión empeoró el
  corvejón; con la regla de varias curvas se abstiene. En la práctica casi
  nunca mueve nada: tratarlo como experimental.
- `tools/read_blend_armature.py` lee el esqueleto de un .blend sin Blender,
  para validar contra rigs hechos a mano.

Pelo en tarjetas: las piezas abiertas, planas (tiras de pelo, planos sueltos;
al menos un 20 % de aristas de borde) no entran en el campo ni en el ajuste,
y cada uno de sus vértices toma los pesos del vértice más cercano del resto
(`cards="auto"`; `cards=False` usa la malla entera). No se aplica si sin ellas
el modelo encoge por debajo del 80 % de su tamaño en algún eje. En el pastor
alemán evita que la cola se meta por una pata; ningún otro modelo de prueba
tiene tarjetas. Con la misma opción, si hay un cuerpo principal (una pieza
que abarca al menos el 90 % de la diagonal del modelo), las piezas sueltas
pequeñas (menos del 15 %: ojos, dientes, lengua) tampoco entran en el ajuste:
en el pastor, la boca abierta bajaba la cabeza un 11 % de su altura. Si sin
esas piezas el rig falla o sale con avisos peores, se usa el de la malla
entera (el caballo "Alex" lo necesita: sus patas son piezas cerradas unidas
por tiras abiertas).

Caballos con cola colgante: `templates/horse_alex_tail.yaml` (grupo `horse_tail`)
es `horse_alex` con tres articulaciones más en la cola (`tailmid`, `taillow`,
`tailend`: tres tramos que se doblan, para que pueda ondular), colgando hasta
los corvejones, y una en la base del cuello (`neckbase`): en
`horse_alex` el cuello cuelga de la misma articulación que mueve la espalda, y
no se puede subir o bajar sin mover el lomo. Con `horse_alex` la cola es solo su base y, en
caballos de cola larga, la cola quedaba como un hueso recto en diagonal o sus
piezas tomaban los pesos de las patas traseras ("Alex").

Cola por una pata: si un hueso de la cola (salvo el primero) pasa a menos de
un 3 % del tamaño del modelo de la parte baja de una pata (de la rodilla o el
codo hacia abajo), el rig lleva el aviso "the tail … runs along a leg".
`rig_mesh_best` trata las variantes con avisos anatómicos como antes y, si
todas los tienen, se queda con el más leve: una cola que no llega a la punta
antes que un pie lejos del suelo o una cola por una pata.

Extremidades finas: si algún pie queda lejos del suelo (partes más finas que
2τ, que no entran en el grafo), `rig_mesh` reintenta solo con el campo de
distancia "inflado" 2τ para la discretización (`inflate="auto"`; se puede
fijar un valor o 0). Mallas muy detalladas: el campo se calcula sobre una
versión simplificada (`field_max_triangles`, 20 000 por defecto).

Las plantillas YAML usan +Y arriba y miran a +Z. El lado "l" de las
plantillas está en −X.

Pruebas (unos minutos en total): `tests/test_sdf.py`, `tests/test_discretize.py`,
`tests/test_embed.py`, `tests/test_rig.py`, `tests/test_animation.py`, `tests/test_keyframes.py` y `tests/test_landmarks.py`. Las dos últimas necesitan las
plantillas en `templates/`.

Herramientas de depuración (necesitan matplotlib): `tools/preview_sdf.py`,
`tools/preview_graph.py`, `tools/preview_embedding.py`, `tools/preview_rig.py`,
`tools/survey_models.py`, `tools/preview_animation.py`.

## Mallas admitidas

Además de mallas cerradas, el signo y la distancia toleran agujeros pequeños,
piezas sueltas y piezas que se cruzan (ojos, ropa, extremidades separadas).
La orientación de los triángulos debe ser razonablemente coherente
(normales hacia fuera), y el modelo debe estar con +Y arriba mirando a +Z.


## Probar sin instalar (sin entorno virtual)

autorig se ejecuta directamente desde esta carpeta. El lanzador comprueba las
dependencias y, si falta alguna, da la orden para instalarla en la subcarpeta
`_deps/` (no toca el Python del sistema; para quitarlo todo, se borra `_deps/`):

```
python run.py                 # comprueba dependencias y abre el visor con models/male.obj
python run.py tests           # pruebas rápidas
python run.py rig models/wolf.obj dog     # rig sin visor, guardado junto al modelo
```

Solo NumPy es imprescindible: las plantillas se leen sin PyYAML (lector
mínimo propio, `autorig/miniyaml.py`); PyYAML solo hace falta para los clips
de animación YAML. Para el visor: `PySide6-Essentials` (basta la versión
reducida) y `PyOpenGL`. Con todo, `_deps/` ocupa unos 350 MB.

En Debian, `run.py` detecta la versión y propone dos caminos:

- Debian 13 (trixie) o posterior: todo con paquetes de Debian, sin pip:
  `sudo apt install python3-numpy python3-yaml python3-opengl python3-pyside6.qtopenglwidgets python3-pyside6.qtopengl`
- Debian 12 (bookworm) o derivadas como Ubuntu 24.04: sus repositorios no
  tienen PySide6; el visor necesita pip (`sudo apt install python3-pip` si
  falta) para instalarlo en `_deps/`. `pip install --target` funciona sin
  forzar nada pese a la protección del Python del sistema (PEP 668).
- Con el PySide6 de pip y sesión X11, Qt 6 necesita la biblioteca del
  sistema `libxcb-cursor0`; si falta, el visor no arranca ("could not load
  the Qt platform plugin xcb") y `run.py` avisa antes con la orden para
  instalarla.

## Animaciones y modelos incluidos (Quaternius, CC0)

- `animations/quaternius/`: las 43 animaciones de la Universal Animation
  Library en BVH, en el sitio y con desplazamiento (10 avanzan), con índice.
- `models/quaternius/`: hombre, mujer y maniquí en OBJ, con su rig de
  autorig ya guardado.
- `animations/quaternius/clips_humanoid/`: las mismas, como clips de
  keyframes editables (eje y ángulo en grados), con el 18 % de los valores y
  un error máximo de 0,53 % de la altura de mediana. Se cargan en el visor
  con "Cargar animación…". Convertir otras: `python tools/to_clip.py anim.bvh humanoid salida.yaml`.
- El visor ofrece las animaciones automáticamente a cualquier rig humano:
  `python run.py viewer models/quaternius/superhero_female.obj`

## Skinning en el juego

`autorig.deform.skin_method(vértices, índices, pesos, transformaciones, método)`
con método "lbs" (linear blend), "dqs" (cuaterniones duales: conserva el
volumen en las torsiones) o "mix" (media de los dos: atenúa el abultamiento
del DQS en las flexiones). Índices y pesos: las 4 mayores influencias por
vértice (`Rig.influences()` o el npz guardado). DQS y mezcla requieren
transformaciones rígidas, que es lo que da la cinemática directa de autorig.

## Visor

```
pip install PySide6 PyOpenGL          # dependencias opcionales, solo para el visor
python -m autorig.viewer                         # abrir o soltar un fichero
python -m autorig.viewer modelo.obj -p humano    # riggea (o carga el rig guardado) y anima
python -m autorig.viewer personaje.glb           # glTF / GLB con su rig y sus animaciones
```

Skinning LBS, DQS (cuaterniones duales) o mezcla, en la GPU; grupos de plantillas con elección automática de variante,
animaciones BVH / clips YAML / glTF transferidas al rig (modo pose o delta),
rig guardado junto al OBJ ("Guardar rig"; al reabrir el OBJ se carga sin
riggear), clic en un hueso para ver sus pesos, nombres de articulaciones (N),
capturas. Basado en el visor de rigs del equipo.

## Si el visor se queda colgado

Ctrl+C en la terminal lo cierra siempre. Para ver dónde está atascado:
`kill -USR1 <pid>` desde otra terminal (imprime la pila de cada hilo y el
visor sigue). Los diálogos de ficheros son los propios de Qt, no los nativos
del escritorio, y la reproducción se pausa mientras están abiertos.

## Plantilla automática

El desplegable de plantillas del visor tiene por defecto **automática (según
la forma)**: cuenta las patas (secciones de la malla cortada a un 12 % de su
altura) y mira la postura (alto / largo) para elegir humano, perro, caballo,
terópodo o reptil. `run.py rig modelo.obj` hace lo mismo si no se indica
plantilla. Mientras se riggea un modelo, la animación se pausa y se muestra
un aviso en la vista.

## Vistas del visor

Indicador de ejes abajo a la izquierda (X rojo, Y verde, Z azul): clic en un
extremo para mirar por ese eje (otra vez, desde el lado opuesto). Con la vista
3D enfocada: 1 frente, 3 lado, 7 arriba (Ctrl: lado opuesto), 5 ortográfica /
perspectiva, 4 / 6 y 8 / 2 giran un paso (15°, 30°, 45° o 90°, en el recuadro
"Vista" del panel, que también puede ajustar el giro con el ratón a pasos
enteros). Útil con el editor: los giros y la cinemática inversa trabajan en el
plano de la pantalla, así que una vista de frente ortográfica da un plano
frontal exacto.

## Editor de keyframes (en el visor)

"Nuevo clip" o "Editar clip…" (por ejemplo, uno de
`animations/quaternius/clips_humanoid/`), y luego:

- clic en un hueso: se edita la articulación donde empieza (el antebrazo
  gira el codo; la cabeza, el cuello);
- arrastrar desde ese hueso, o Ctrl + arrastrar desde cualquier sitio: gira
  la articulación respecto a la vista; con Mayús, torsión sobre el hueso;
- con "Clave automática", al soltar queda una clave en el instante actual;
  K fija una clave de la articulación, Mayús+K la de toda la pose (todas las
  articulaciones, un solo paso de deshacer), Supr la borra, `[` y `]` saltan
  entre claves;
- campo "Tiempo" con el número de fotograma y "A fotogramas" (24, 25, 30 o
  60 fps): la barra, las marcas y las claves nuevas caen en fotogramas
  exactos;
- las claves son por articulación: con una sola clave, la articulación
  mantiene esa pose todo el clip (también antes). Conviene fijar la pose
  completa (Mayús+K) en el primer instante antes de tocar otros;
- cinemática inversa (casilla o tecla I): arrastrando **cualquier hueso**,
  su articulación sigue al cursor y la cadena de encima se ajusta sola, con
  un solo paso de deshacer. Por defecto, la cadena llega hasta la primera
  ramificación (pecho, cadera): la muñeca mueve hombro y codo; el codo, el
  hombro; la cadera, la parte baja de la columna; una articulación que
  cuelga de una ramificación (hombro, cuello) se gira; arrastrar la raíz
  mueve todo el cuerpo (claves de la raíz). El selector "Cadena IK" fuerza 1
  a 4 huesos. Un hueso apunta al cursor; dos, solución analítica que
  conserva el plano en que se dobla la extremidad (casi recta: rodillas
  hacia delante, codos hacia atrás); tres o más, FABRIK; fuera de alcance,
  se estira hacia el punto. Con "Mantener la orientación de la mano / el pie" (activada por
  defecto), el extremo conserva su orientación en el mundo: un pie plano
  sigue plano al levantarlo; su giro también queda como clave;
- Ctrl+Z / Ctrl+Mayús+Z deshacen y rehacen; Ctrl+S guarda el clip (YAML);
- la línea de tiempo marca las claves de la articulación elegida (rombos) y
  las de las demás (marcas tenues); clic en ella para ir a ese instante;
- duración, bucle e interpolación se cambian en el panel.

Los clips se editan en el espacio de su esqueleto de referencia: los nuevos,
en el de la plantilla con la que se riggeó el modelo. Así sirven para
cualquier modelo riggeado con esa plantilla (o con su variante A / T). Un
giro de 0° en una clave es la pose de reposo de la plantilla, que puede
diferir algo de la del modelo concreto. La lógica está en
`autorig/clip_editor.py` (sin dependencias de Qt) y se prueba con
`tests/test_clip_editor.py`.
