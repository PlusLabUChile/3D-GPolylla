# Antecedente de Magdalena Álvarez y oráculos Polylla

## Fuentes al 2026-12-08

El perfil de Álvarez en el +Lab identifica su proyecto de generación
poliédrica. El DCC lista una tesis de 2025, *Polyhedral Mesh Generation:
Optimization and Evaluation*, bajo la dirección de Nancy Hitschfeld.
La ficha del DCC no indica el nombre de quien la presentó. La búsqueda
por título, autora y tema no permitió confirmar la autoría ni
localizar un PDF público de su memoria. La búsqueda directa del
repositorio redirigió a la verificación de acceso. Las referencias
de página de este documento corresponden a los artículos.
[Perfil +Lab](https://meshinglab.dcc.uchile.cl/author/magdalena-alvarez/)
[Ficha DCC](https://dcc.uchile.cl/nosotros/academico/nhitschfeld/)
[Consulta al repositorio](https://repositorio.uchile.cl/discover?query=Polyhedral%20mesh%20generation)

Se guardó la nota de investigación de Salinas, Álvarez y Hitschfeld
en `ext/tesis-alvarez/P005.pdf` y su versión ampliada en
`ext/tesis-alvarez/2310.03665v2.pdf`. La versión ampliada incluye
el Algoritmo 4 en la p. 6. La nota describe la misma reparación en
§3.3, p. 3. El preprint v1 describe también Polylla Edge.
[Nota SIAM IMR 2025](https://internationalmeshingroundtable.com/assets/research-notes/imr33/2019-compressed.pdf#page=3)
[Versión ampliada, Algoritmo 4](https://arxiv.org/pdf/2310.03665v2#page=6)
[Preprint v1](https://arxiv.org/pdf/2310.03665v1)

### Repositorio de los autores

| Rama remota | HEAD | Fecha | Contenido |
|---|---|---|---|
| `main` | `1c6e488` | 2022-11-30 | Prototipo de Salinas. |
| `pruebas` | `50ce362` | 2023-09-20 | Pruebas del prototipo. |
| `pruebasArchivos` | `aba4d3a` | 2023-12-11 | Pruebas de archivos y datos. |
| `experiments` | `11b46b1` | 2024-08-29 | Criterios Face y resultados experimentales. |
| `new_version` | `c1158b1` | 2024-09-11 | Rama por defecto, última versión con comparadores y reparación recursiva. |

El checkout está separado de la rama en
`ext/polylla-alvarez/`, fijado a `c1158b1345584dde909834d9cd298aeb3f2c181d`.
Edge expone un solo criterio en los cinco HEAD. Entre `main` y
`new_version`, los cambios de `PolyllaEdge.py` se limitan a la
exportación OFF. El ejecutable Edge de Álvarez conserva la lógica de
Salinas, incluido el cierre por módulo del abanico abierto y la
separación por tramos del abanico.
[Fuentes fijadas](https://github.com/Magdalena-Alvarez/3D-Polylla/tree/c1158b1345584dde909834d9cd298aeb3f2c181d)

## Criterios de unión disponibles

Face escoge una cara por tetraedro y recorre las conexiones que esa
elección abre. Una cara terminal es la máxima compartida por dos
tetraedros o la máxima de un tetraedro en el borde.
La tabla usa $A$ para área, $d_i$ para **longitud al cuadrado**,
$m=\max d_i$, $s=\sum d_i/2$ y
$h=(s-d_1)(s-d_2)(s-d_3)/s$. Las fórmulas son las que
ejecuta el fork y pueden diferir de los radios geométricos.
[Versión ampliada, pp. 4–6](https://arxiv.org/pdf/2310.03665v2#page=4)
[Código Face, líneas 18–342](https://github.com/Magdalena-Alvarez/3D-Polylla/blob/c1158b1345584dde909834d9cd298aeb3f2c181d/PolyllaFace.py#L18)

| Variante | Opción original | Puntaje que maximiza |
|---|---|---|
| `face-alvarez-area-repair` | `a` | $A$ |
| `face-alvarez-incircle-repair` | `r` | $h$, expresión de Herón con distancias cuadradas |
| `face-alvarez-circumcircle-repair` | `R` | $d_1 d_2 d_3/(4A)$ |
| `face-alvarez-tra-repair` | `tra` | $A/[m\sum d_i/(4\sqrt{3}A)]$ |
| `face-alvarez-are1-repair` | `are1` | $A d_1 d_2 d_3/(2\sum d_i)$ |
| `face-alvarez-are2-repair` | `are2` | $A h/m$ |
| `edge-alvarez-longest` | Única | Longitud de la arista, evaluada al cuadrado |

`are3` está implementado como método experimental con puntaje
$Am/[d_1 d_2 d_3/(4A)]$. La entrada viene comentada en el
despachador de ambas ramas experimentales, por lo que queda fuera
de los criterios ejecutables del fork fijado. Edge visita las
aristas de mayor a menor longitud y propaga por las aristas máximas
de los tetraedros incidentes. C3 usa la reparación nativa de cada
clase.
[Código Edge, líneas 10–182](https://github.com/Magdalena-Alvarez/3D-Polylla/blob/c1158b1345584dde909834d9cd298aeb3f2c181d/PolyllaEdge.py#L10)

## Diseño experimental que se puede reconstruir

- La versión ampliada, pp. 7–11, compara área y radio inscrito en
  cubos Random, Poisson, Grid y Quality, con objetivos de
  500, 1.000, 5.000, 10.000 y 50.000 vértices. Las tres primeras
  familias usan muestreo uniforme aleatorio, disco de Poisson y grilla
  equiespaciada, respectivamente. Quality cambia la cota de volumen
  de TetGen. Mide tamaños de entrada y salida, caras barrera, celdas
  con barreras, celdas unitarias, máximo y media de tetras por celda,
  reducción y tiempo. §4.1 agrega una comparación de incidencias con
  Voronoi dual para Quality. Para reducción se usan los valores de
  la tabla, que en la nota breve (p. 4) son 69,5 % por área y 67,4 %
  por radio, con un orden distinto al que sugiere la prosa.
  [Versión ampliada, §4](https://arxiv.org/pdf/2310.03665v2#page=7)
  [Nota SIAM, tabla 1](https://internationalmeshingroundtable.com/assets/research-notes/imr33/2019-compressed.pdf#page=4)
- Los JSON del fork muestran Random, Poisson, Uniform y Semiuniform
  para objetivos cercanos a 1k, 5k, 10k, 15k, 20k, 30k, 40k y 50k,
  con casillas faltantes. Los rótulos registrados son `a`, `r`,
  `tra`, `are1` y `are2`. Se guardaron proporción de celdas
  convexas y con kernel, razones de aristas, volumen y área,
  estadísticas de caras y tetras por celda, barreras y tiempo.
  Estos registros aportan contexto para los contrastes de C3.
  Las familias y generadores de C1 se mantienen para comparar con
  Cavidades sobre entradas idénticas.
  [Resultados experimentales del fork](https://github.com/Magdalena-Alvarez/3D-Polylla/tree/c1158b1345584dde909834d9cd298aeb3f2c181d/Experiments/Results)

## Adaptación y alcance de la reconstrucción

- Se copian cinco módulos Python comprobados por SHA-256 a una
  carpeta de trabajo fuera del checkout y se ejecuta con `-I`
  en un proceso por variante. `matplotlib.pyplot` y `tetgen`
  se representan con módulos vacíos para satisfacer importaciones
  que el constructor Face no usa. Se ejecutan sólo las clases de generación del fork.
- El adaptador preserva las filas de `.node` y `.ele`, remapea
  a índices densos y deriva caras, aristas y vecinos de `.ele`.
  Los IDs de cara y arista siguen el orden lexicográfico de sus
  vértices. Para Álvarez, las cuatro caras del tetraedro se recorren
  como en `newMesh.py` (123, 234, 341, 412). Las seis aristas usan
  el orden lexicográfico. La frontera tiene vecino `-1`. Los
  empates y las decisiones que dependen de ID quedan condicionados
  a esta numeración, que puede diferir de la salida `.face` original.
- El abanico se recorre por adyacencias de cara, comenzando en el
  tetraedro de menor ID en un extremo si es abierto, o en el
  tetraedro de menor ID si es cerrado. La dirección se decide con
  el vecino de menor ID. Se incluyen las caras terminales del
  abanico abierto. Edge recibe la secuencia abierta y aplica su
  cierre cíclico original. Face recibe las incidencias de cada
  arista en el orden físico y su `.sort()` original las ordena
  in situ. Se conservan la semilla de la cara barrera, el divisor
  $k-1$, la decisión de conservar una celda inicial sin puntas
  y el comportamiento distinto de la llamada recursiva vacía.
- `.sort()` es incompatible con P005. Los IDs se asignan por
  orden de entrada o por la numeración canónica y no codifican
  el ciclo alrededor de la arista. El contador contrafactual
  conserva el avance y módulo del fork en cada llamada observada
  y compara la cara elegida con el abanico físico original. Así
  mide el efecto de ordenar sobre la decisión local. El cambio
  de semillas y el divisor $k-1$ son discrepancias adicionales,
  por lo que el contador no atribuye fallas de cobertura al
  ordenamiento por sí solo.
- `face-alg4-{area,incircle}` implementa nuestra reconstrucción
  del Algoritmo 4. Usa área de producto cruz o $2A/P$ y orden total
  con cuantización relativa $10^{-12}$ y desempate por ID
  de cara, como la comparación geométrica C1. Desde la barrera
  en posición $i$ recorre el ciclo de $k$ caras por adyacencia
  y toma la mediana inferior $(i+\lfloor k/2\rfloor)\bmod k$.
  Corta `f_m` y recorre desde ambos tetras adyacentes sin repetir
  visitas. Si quedan barreras, repite sobre cada componente.
  Con barreras sin puntas conserva la pertenencia y retira
  esas caras de la representación de frontera, siguiendo la
  alternativa descrita en P005 p. 6. Este fallback se contabiliza
  y la frontera resultante pasa por V0.
- La pertenencia se numera por primera aparición de tetraedros.
  Se auditan ausencias, duplicados, índices inválidos, topología
  y barreras aún emitidas. La evaluación C1 reconstruye la
  frontera a partir de la pertenencia. Las métricas calculadas
  sobre una partición completa que falla V0 se interpretan
  como diagnóstico de esa partición.

## Cobertura y V0 en el humo de C1

Cada par cuenta mallas con cobertura exacta / mallas que pasan V0,
de cuatro por tamaño (Random, Poisson, Grid y Quality, semilla 1).
La muestra tiene 156 ejecuciones de oráculo. El código de Álvarez
por Face completó 36 de 72 particiones y 4 pasaron V0. Los dos Edge
entregaron las mismas 12 pertenencias, con una exclusión por V0.
La reconstrucción Alg4 cubrió todos los tetraedros de las 12 mallas
con ambos criterios. Usó el fallback por falta de puntas en una celda
por área y cuatro por radio. V0 también detectó fronteras no manifold
tras la reparación.

| Variante | 500 | 1.000 | 5.000 |
|---|---:|---:|---:|
| `face-area-repair` | 3/2 | 2/1 | 1/1 |
| `face-incircle-repair` | 4/2 | 3/1 | 1/1 |
| `face-incircle-legacy-repair` | 3/2 | 4/2 | 2/1 |
| `edge` | 4/4 | 4/3 | 4/4 |
| `face-alvarez-area-repair` | 2/0 | 2/0 | 1/0 |
| `face-alvarez-incircle-repair` | 3/0 | 2/0 | 2/0 |
| `face-alvarez-circumcircle-repair` | 2/1 | 2/0 | 1/0 |
| `face-alvarez-tra-repair` | 4/1 | 3/1 | 3/1 |
| `face-alvarez-are1-repair` | 1/0 | 2/0 | 1/0 |
| `face-alvarez-are2-repair` | 3/0 | 2/0 | 0/0 |
| `edge-alvarez-longest` | 4/4 | 4/3 | 4/4 |
| `face-alg4-area` | 4/2 | 4/2 | 4/2 |
| `face-alg4-incircle` | 4/2 | 4/1 | 4/1 |

El orden por ID cambió el orden físico en 91.631 de 98.444 llamadas
a `.sort()`. En 63.403 (64,4 %) cambió la cara de corte con el
avance y módulo del fork fijos. No hubo abortos del oráculo en esta
muestra. Un caso reproducible es Random 500, área, con 362 cambios
de cara media en 576 ordenamientos y 13 celdas con frontera no
manifold en arista.

Los conteos de validez por celda del auditor corresponden a topología
sobre pertenencias. Las barreras todavía emitidas en Face se informan
como un criterio adicional de exclusión por malla.
