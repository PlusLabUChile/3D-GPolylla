# Ejecución VEM del 7 de diciembre de 2026

Se compiló 3D-GPolylla en Release, se completó V0 sobre las 492 combinaciones
sintéticas archivadas de C1 y se ejecutó V1 sobre las ocho mallas publicadas
disponibles localmente. V1 quedó incompleto por falta de las demás series
requeridas. La ejecución se detuvo antes del piloto V2.

## Preparación y verificación

- Base `01500668c8a73b225d6ca1acc06f139486e46dcc`, rama
  `codex/vem-20261207`, WSL2 con Intel Core Ultra 5 245KF, 14 procesadores
  lógicos y 15,48 GiB de RAM. Se revisaron el plan completo, el registro de
  C1 y la sección de P035 sobre convergencia.
- Release con GCC 15.2.0 y CMake 4.2.3. Se reutilizaron las fuentes locales
  de Eigen 3.4.0, GoogleTest 1.17.0, QuickHull y polyhedron-kernel, fijadas por
  revisión en el manifiesto. CMake 4.2.3 requirió
  `CMAKE_POLICY_VERSION_MINIMUM=3.5` para las dependencias antiguas.
- `ctest --test-dir build --output-on-failure` pasó **11/11**. La suite
  Python, con el ejecutable Release habilitado para las pruebas de CLI, pasó
  **17/17**. La prueba nueva de parche incluye seis pirámides con base
  cuadrangular y un grado de libertad interior. También se verificaron el
  laplaciano fabricado, el rechazo de una celda desconectada y el estimador
  espectral contra una matriz diagonal conocida.
- `pypolydim==4.0.1` no se pudo instalar. Tanto la consulta explícita al
  índice de PyPI como `curl` fallaron al resolver `pypi.org`. Pip agotó
  el intento de consulta y reportó que no encontró una distribución. La falta de
  acceso impidió verificar su API 3D. El intento de `sudo -n true` también
  quedó bloqueado por `no new privileges`. Se recuperaron NumPy 2.5.4 y SciPy
  1.18.1 de la caché local, se verificaron sus hashes y se instalaron sin
  índice en un entorno aislado de CPython 3.14.4.
- Se usó el VEM propio de orden 1 en Python/SciPy. La proyección de energía
  usa el promedio nodal para fijar la constante, y la estabilización
  dofi-dofi usa la raíz cúbica del volumen como escala local. Se impuso
  Dirichlet por eliminación y se resolvió con PCG y precondicionador Jacobi.
  Se integró la carga y los errores con cuadratura Gauss-Legendre de cuatro
  puntos por eje y una transformación de Duffy sobre tetraedros con signo.
  El error relativo H¹ usa el seminorma, y el L∞ es una aproximación
  muestreada en los vértices de cada celda con la solución proyectada.

## V0 · Fronteras aptas para VEM

Se omitieron la integración de C1 y el diagnóstico diferencial de Face
solicitados en los ítems 1 y 2 del plan. Para el ítem 3, el gate reconstruyó
las caras exteriores desde la pertenencia y las incidencias tetraédricas.
Verificó cobertura, conectividad por cara, dos incidencias orientadas por
arista, conectividad del enlace de cada vértice y de la frontera, volumen
orientado positivo y orientación opuesta de las caras compartidas. Las
mallas que rechazó C1 entran en el denominador de mallas. El denominador de
celdas incluye las particiones disponibles.

El formato de pertenencia de C1 descarta las caras internas. Para Face sin
reparación se reconstruyeron aparte las barreras del algoritmo original.
Cada cara interna cuyos dos tetraedros pertenecen a la misma celda y que
ninguno eligió como cara máxima invalida esa celda. Se usaron el criterio
área o radio, el redondeo de C1 y el desempate por cara canónica. Los
conteos por causa pueden solaparse.

| Variante | Celdas válidas | Mallas válidas | Causa principal |
|---|---:|---:|---|
| Cavidades ascendente | 99,73 % | 8/60 (13,33 %) | 2.668 celdas con arista no manifold |
| Cavidades descendente | 99,03 % | 2/24 (8,33 %) | 875 celdas con arista no manifold |
| Cavidades por índice | 99,18 % | 2/24 (8,33 %) | 894 celdas con arista no manifold |
| Cavidades aleatoria | 99,18 % | 2/24 (8,33 %) | 862 celdas con arista no manifold |
| Face área | 58,42 % | 5/60 (8,33 %) | 386.988 celdas con barrera reconstruida |
| Face radio | 64,13 % | 5/60 (8,33 %) | 369.916 celdas con barrera reconstruida |
| Face área con reparación | 99,97 % | 6/60 (10,00 %) | 48 mallas con cobertura incompleta en C1 |
| Face radio con reparación | 99,92 % | 6/60 (10,00 %) | 39 mallas con cobertura incompleta en C1 |
| Edge | 100,00 % | 57/60 (95,00 %) | 3 mallas rechazadas por desconexión en C1 |
| Pares | 100,00 % | 60/60 (100,00 %) | Sin fallas observadas |

La discrepancia de Cavidades entre validez por celda y por malla importa
para el piloto. La elegibilidad depende de que **todas** las celdas de la
entrada específica pasen el gate. V0 evalúa topología sobre la partición
tetraédrica conformante de entrada. Las propiedades geométricas adicionales
del método, como tamaño del kernel, quedan fuera de ese criterio.

## V1 · Validación parcial con P035

Se usaron `tet-poisson1.zip` y `poly-poisson1.zip` del archivo de C1, con
cuatro niveles cada uno, fijados en
`8274b2e4d05c47ce65316597cd9a5377a7fdef46` y verificados contra sus SHA-256.
La [fuente publicada](https://github.com/TommasoSorgente/vem-3D-quality-dataset)
declara licencia GPL-3.0. Se reutilizó el lector REGN_FACE de
`validate_published.py` y se volvió a ejecutar su validación geométrica en
una carpeta de trabajo. En el nivel grueso se obtuvo volumen total 1,
175 tetraedros, 140 agregados y ϱ de 0,84837 y 0,83214 respectivamente
(con caras fusionadas). Esta comprobación sólo cubre el nivel grueso.

### Parche y tasas

Cada serie contiene mallas con 64, 542, 3.724 y 30.670 vértices. Se ajustó la
pendiente de log(error relativo) contra log(`N_v^(-1/3)`), donde `N_v` es
el total de vértices. Este tamaño equivalente permite cotejar tendencias
con el gráfico de P035 por número de vértices. La primera pasada del
parche con tolerancia relativa PCG de 1e-13 dejó un error nodal absoluto
máximo de 8,17e-13. Se repitió el parche con tolerancia 5e-16 para acercar
la solución al límite de redondeo en doble precisión. La tolerancia PCG de
las corridas con solución fabricada fue 1e-13.

| Serie | Tasa L² | Tasa H¹ | Tasa L∞ muestreada | Máximo error nodal absoluto del parche | Máximo error relativo H¹ del parche |
|---|---:|---:|---:|---:|---:|
| tet-poisson1 | 1,870 | 0,954 | 1,376 | 1,11e-14 | 2,41e-14 |
| poly-poisson1 | 1,829 | 0,954 | 1,272 | 7,99e-15 | 2,18e-14 |

Las pendientes L² y H¹ se acercan a los órdenes 2 y 1 que describe P035.
En ambas series el error disminuyó en los cuatro niveles. En el nivel
fino, los errores relativos L²/H¹ fueron 0,01892/0,13709 en tetraedros y
0,02008/0,13155 en agregados. No se fijó un orden teórico para L∞. Los
errores de parche observados son del orden de 1e-14 en las mallas más finas.

El nivel de 542 vértices verificó además el cálculo de κ₂ sobre 228 GDL
libres. Lanczos estimó 64,39 para tetraedros y 53,77 para agregados. PCG
usó 54 iteraciones en ambas corridas. El cálculo espectral general se
limita a 100.000 GDL libres y devuelve un valor ausente si ARPACK no
converge. Se dejó desactivado en las curvas de refinamiento.

### Estado del gate

El proceso local tampoco pudo resolver `github.com` ni
`raw.githubusercontent.com`. El archivo de C1
sólo contiene las dos secuencias Poisson descritas. Faltó ejecutar el
parche sobre el resto de las mallas, comprobar la degradación de
`tet-anisotropic`, reproducir las curvas Voronoi y comparar el ordenamiento
completo de ϱ con la Figura 4 de P035. Por eso V1 queda **incompleto**. La
falta de mallas impide hacer esas comprobaciones con cualquiera de los
solvers.

## V2 · Piloto y costo

Se detuvo la campaña antes de generar entradas o medir el piloto Random y
Quality. No hay mediciones comparables de P1 FEM, VEM sobre tetraedros y
aglomerados para este piloto, ni base observada para extrapolar el costo
de V2 a 16k, 64k o 256k vértices. Como referencia de ejecución de V1, las
dos corridas fabricadas de 30.670 vértices registraron 40,06 s y 33,15 s de
ensamblaje, 0,085 s y 0,090 s de PCG y 904 MiB y 799 MiB de RSS máximo por
proceso. Estas corridas compartieron el equipo con otros procesos de
validación y no incluyen el cálculo espectral.

La evidencia se reporta en términos descriptivos. Las hipótesis HV quedan
pendientes de D-03 y de las mediciones correspondientes.

## Reproducción y archivos

Los comandos siguientes se ejecutan desde la raíz del worktree. El entorno
aislado quedó en `/tmp/vem-20261207-venv`. El sandbox montó el directorio
padre de la campaña y los metadatos Git del worktree en modo de solo lectura.
Como alternativa, los datos de trabajo, las ruedas recuperadas, las trazas
y el [manifiesto](../build/manifest.json) quedaron bajo `repo/build/`, que
Git ignora. Los resultados pequeños están en
[`results/vem-20261207/`](../results/vem-20261207/). C1 se leyó desde su
archivo sellado.

```bash
python3 -m venv /tmp/vem-20261207-venv
/tmp/vem-20261207-venv/bin/python -m pip --isolated install --no-index build/ext/{numpy,scipy}/*.whl
nohup bash build/execute-release.sh >build/release.log 2>&1 &
ctest --test-dir build --output-on-failure
export OPENBLAS_NUM_THREADS=1
GPOLYLLA_EXE="$PWD/build/src/exe/GPolyllaExe" \
  /tmp/vem-20261207-venv/bin/python -I -m unittest discover -s tools/tests

c1=/home/vgonzalez/Tesis-experiments/campaign-20261103
nohup /tmp/vem-20261207-venv/bin/python -I tools/run_vem_gate.py \
  "$c1" build/v0 --trabajadores 6 >build/v0-resumen.json 2>build/v0-error.log &
nohup bash build/v1/run.sh >build/v1/ejecucion.log 2>&1 &
nohup bash build/v1/parche-ajustado/run.sh >build/v1/parche-ajustado/ejecucion.log 2>&1 &
```

Ejecutar las etapas en el orden indicado y esperar el término de cada
proceso antes de iniciar el siguiente. V0 escribe un checkpoint atómico
por entrada en `build/v0/`. V1 escribe uno por malla y modo en
`build/v1/`. En V0 se cotejaron las 402 pertenencias disponibles y las
60 entradas tetraédricas con los hashes de C1.

Para retomar el plan, recuperar los demás archivos de P035 en una revisión
fijada y con sus hashes, completar V1 y repetir las pruebas con mVEM si las
tendencias del VEM alternativo difieren de la referencia. Luego, aplicar el
gate a cada malla del piloto Random y Quality antes de medir las variantes,
y usar esos tiempos y RSS para estimar el costo por escala y planificar V2.

Quedó pendiente el commit solicitado. Git devolvió `Read-only file system`
al intentar crear `index.lock` en
`/mnt/c/Users/vigb9/Documents/Tesis/.git/modules/3D-GPolylla/worktrees/repo/`.
Los cambios quedan en el worktree sin commit.

## Reanudación del 7 de diciembre de 2026

Se reutilizaron el entorno aislado con Python 3.14 y pypolydim 4.0.2, y
los 20 archivos de P035 del clon fijado en
`8274b2e4d05c47ce65316597cd9a5377a7fdef46`. Se extrajeron sólo los
pares `.node` y `.ele` que coincidían con el nombre de la serie y un
nivel numérico. Las rutas de destino se construyeron localmente. Se usó
un hilo BLAS por proceso y se mantuvo el registro por malla y solver.

PolyDiM aporta el espacio conforme PCC 3D de orden 1, la proyección de
energía y la matriz dofi-dofi. El envoltorio arma el sistema global, usa
la escala cúbica de volumen en la estabilización, aplica Dirichlet por
eliminación y resuelve con PCG/Jacobi, igual que el solver propio. La carga
VEM usa la media nodal. P1 usa las funciones baricéntricas tanto para la
rigidez como para la carga. Para los pares publicados se identificaron
los tetraedros originales por geometría e incidencias. PolyDiM los usó
para calcular la geometría de la celda no convexa y para la cuadratura.
El solver propio sobre las series publicadas usó la integración con signo
descrita arriba. El piloto usó los subtetraedros originales en las tres
implementaciones. La API se verificó con el ejemplo de Poisson PCC y con
pruebas de parche, incluidas pirámides de base cuadrangular con un GDL
interior. [Repositorio de PolyDiM](https://github.com/AURION-Polito/PolyDiM)

### V0 · Diagnóstico de Cavidades

Se mantuvo el gate estricto. De las 60 mallas de Cavidades ascendente,
8 lo pasaron. Se habían detectado 2.668 celdas con aristas no manifold.
En `random_1000_s1`, `random_1000_s2` y `quality_5000_s1` se volvieron
a observar 2, 7 y 8 celdas de ese tipo, respectivamente.
`quality_1000_s1` sirvió de control válido.

Por ejemplo, en la celda 507 de `random_1000_s1`, la arista
`(13, 980)` tiene cuatro triángulos de frontera distintos, con terceros
vértices 919, 990, 389 y 888. Al intersectar transversalmente la arista,
los tetraedros de la celda forman dos sectores disjuntos. La sección
local tiene cuatro ramas de frontera en el mismo punto. Una subdivisión
coplanar de una cara produciría dos incidencias sobre la arista
compartida. En este caso hay un contacto de la celda consigo misma por
una arista.

El solver propio detuvo el ensamblaje en las tres mallas afectadas.
PolyDiM, con la subdivisión original y las caras ya orientadas por los
tetraedros, produjo matrices finitas para las tres celdas examinadas y
resolvió las tres mallas en un ensayo instrumentado que omitió el gate.
Los errores nodales absolutos de parche fueron 3,52e-13, 1,35e-12 y
5,33e-15. La capacidad de ensamblar el sistema no elimina el contacto
ni verifica las hipótesis geométricas de P035. El piloto conserva estas
mallas fuera de la comparación y registra `gate_estricto`. Los
identificadores, coordenadas, incidencias y resultados del ensayo se
guardaron en [el diagnóstico V0](../results/vem-20261207/v0-investigacion.json).

### V1 · Series publicadas

Se encontraron 75 mallas en 15 series. Los archivos numerados con
sufijos 1 y 2 se concatenaron por nivel cuando eran volúmenes del mismo
conjunto. Se intentaron las 150 combinaciones. Se obtuvieron
75/75 soluciones con el solver propio y
74/75 con PolyDiM.

Se ajustó log(error relativo) contra log(`N_v^(-1/3)`). La tabla muestra
L², H¹ y L∞ muestreada, en ese orden. La última columna muestra los
niveles donde se obtuvieron ambos resultados.

| Serie | Solver propio L² / H¹ / L∞ | PolyDiM L² / H¹ / L∞ | Niveles comparables |
|---|---:|---:|---:|
| hex-anisotropic | 0,88 / 0,52 / 0,87 | 0,92 / 0,53 / 1,03 | 5/5 |
| hex-parallel | 1,75 / 0,99 / 1,47 | 1,93 / 0,99 / 1,48 | 5/5 |
| hex-uniform | 1,92 / 1,05 / 1,55 | 2,08 / 1,04 / 1,57 | 5/5 |
| poly-parallel | 1,48 / 0,76 / 0,91 | 1,49 / 0,76 / 0,89 | 5/5 |
| poly-poisson | 1,88 / 0,98 / 1,42 | 1,92 / 0,98 / 1,43 | 5/5 |
| poly-random | 1,82 / 0,92 / 1,38 | 1,79 / 0,89 / 1,41 | 4/5 |
| tet-anisotropic | 0,82 / 0,49 / 0,78 | 0,82 / 0,49 / 0,78 | 5/5 |
| tet-bcl | 1,97 / 1,06 / 2,04 | 1,97 / 1,06 / 2,04 | 5/5 |
| tet-parallel | 1,46 / 0,75 / 1,07 | 1,46 / 0,75 / 1,07 | 5/5 |
| tet-poisson | 1,91 / 0,98 / 1,49 | 1,91 / 0,98 / 1,49 | 5/5 |
| tet-random | 1,82 / 0,85 / 1,42 | 1,82 / 0,85 / 1,42 | 5/5 |
| tet-uniform | 1,75 / 0,92 / 1,67 | 1,75 / 0,92 / 1,67 | 5/5 |
| voro-bcl | 1,64 / 0,92 / 1,44 | 1,88 / 0,93 / 1,60 | 5/5 |
| voro-poisson | 1,51 / 0,86 / 1,22 | 1,80 / 0,87 / 1,27 | 5/5 |
| voro-random | 1,51 / 0,88 / 1,09 | 1,83 / 0,90 / 1,17 | 5/5 |

Como en P035, la anisotropía degradó las tasas en `tet-anisotropic`
(L² 0,82, H¹ 0,49) y en
`hex-anisotropic` (L² 0,92, H¹ 0,53
con PolyDiM). Las series regulares, como `tet-uniform`, `tet-bcl` y
`hex-uniform`, se acercaron a los órdenes 2 y 1. El ajuste global de
`tet-parallel` y `poly-parallel` quedó bajo esos órdenes, con una
pendiente L² de 2,54 y
2,53 entre sus dos niveles más
finos. Se reproduce la mejora al final del refinamiento de P035,
mientras que las tasas globales muestran el efecto de los niveles gruesos.

El error nodal absoluto del parche quedó en 1e-12 o menos en 72 de 75
mallas con el solver propio y en 61 de 74 con PolyDiM. Los máximos
fueron 9,40e-09 (`poly-random2`, nivel 4) y 5,55e-10
(`voro-poisson`, nivel 4), respectivamente.

El parche unitario con un GDL interior queda cerca del redondeo de
máquina. En las grillas publicadas, los máximos consignados arriba
exceden ese nivel. En `voro-poisson`, nivel 4, se midió un defecto
máximo de reproducción lineal de 2,28e-10 en la proyección local de
PolyDiM, en la celda 14504. El problema ya aparece antes de la solución
global en ese caso.

En los 74 niveles comparables, la mediana de
`|error_poly-error_propio| / error_propio` fue
1,20 % (L²), 0,19 % (H¹) y 0,77 % (L∞).
Los máximos respectivos fueron 46,38 %, 8,14 % y 28,11 %.
Los tetraedros permitieron un control con el mismo espacio lineal. En caras
poligonales, los dos solvers pueden diferir en la proyección y la
estabilización local. También difirió la cuadratura de las series `poly-*`.

La importación inicial de GeDiM por inferencia sustituyó caras de algunas
mallas, incluso en ejecuciones que terminaron. En `voro-bcl`, nivel 2,
la celda 213 tenía 24 vértices y la importación inferida le asignó 26.
Se cambió a conectividad explícita por identificadores de vértice y se
repitió la importación afectada. Las auditorías y los intentos originales
quedaron en los datos de trabajo.

PolyDiM quedó sin solución en `poly-random2`, nivel 4. GeDiM devolvió
`Convex Cell 3D face not found` al asociar una cara con su subdivisión
tetraédrica. Los reintentos con conectividad explícita, bloques menores
y revisión de la orientación conservaron la falla. El solver propio
completó esa malla. Los datos incluyen
[V1 por malla](../results/vem-20261207/v1-completo-mallas.csv),
[las tasas](../results/vem-20261207/v1-completo-tasas.csv) y
[la comparación por nivel](../results/vem-20261207/v1-comparacion-solvers.csv).


### V2 · Piloto Random y Quality

Se usó una semilla. Se reutilizaron las dos entradas de ~1k de C1 y se
generaron los tamaños ~4k con TetGen archivado. Los cuatro controles P1 y
los VEM sobre tetraedros pasaron. Pares pasó en las cuatro entradas, Edge
en tres y Cavidades sólo en Quality de 995 vértices. Ninguna variante de
Face con reparación quedó elegible. En seis combinaciones no se consiguió
una partición, y en dos la frontera reconstruida rechazó la partición
resultante. En total se obtuvieron 28 soluciones y se registraron 24
exclusiones por combinación de entrada, variante y solver.

Los rangos incluyen las variantes que resolvieron cada entrada. Se midió
un proceso de solver por vez para el piloto, con corridas V1 en paralelo.
El RSS máximo se obtuvo de `VmHWM` por proceso. κ₂ se estimó con Lanczos
y desplazamiento e inversión en el extremo inferior para estas matrices.

| Familia y tamaño efectivo | Ensamblaje (s) | PCG (ms) | RSS (MiB) |
|---|---:|---:|---:|
| Quality 995 | 0,48–1,47 | 1,69–2,89 | 110,79–150,37 |
| Quality 3867 | 2,25–5,05 | 3,66–7,37 | 150,93–194,74 |
| Random 1000 | 0,89–1,67 | 2,25–3,28 | 119,41–151,64 |
| Random 4000 | 3,67–6,52 | 10,93–12,62 | 180,62–226,21 |

En tetraedros de Random, κ₂ subió de 1,22e5 a 2,28e6 y el error relativo H¹
de VEM pasó de 3,88 a 7,61. En Quality, κ₂ subió de 40,1 a 195,4 mientras
el error H¹ cayó de 0,404 a 0,246. Edge redujo κ₂ en Random de 4.000
vértices a 1,19e6 con el solver propio y a 1,23e6 con PolyDiM. En Quality
de 995 vértices, Cavidades tuvo menor κ₂ que en tetraedros con los dos
solvers, junto con mayor error L². Los resultados son de una semilla.

Para extrapolar se ajustó una potencia de dos puntos por familia, variante
y solver para cada tiempo, y una recta de dos puntos para el RSS. La tabla
muestra el rango de los tres métodos sobre tetraedros para las dos familias.
El tiempo suma ensamblaje, PCG y cálculo de errores. Se excluyen la
generación de malla, la aglomeración, la validación topológica y κ₂.

| Vértices | Cálculo sin κ₂ (s) | RSS (GiB) |
|---:|---:|---:|
| 16000 | 19,5–40,9 | 0,37–0,51 |
| 64000 | 58,8–163,6 | 1,20–1,68 |
| 256000 | 181,8–654,4 | 4,49–6,36 |

El modelo es de planificación y su incertidumbre aumenta con la escala.
Cavidades y Face con reparación carecen de dos tamaños válidos por
familia para extrapolar. El CSV conserva los costos extrapolados de Pares
y Edge cuando hay dos observaciones. Conviene medir el nivel 16k antes de
reservar capacidad para los tamaños mayores.

Los datos por corrida y las estimaciones por variante están disponibles en
[el piloto V2](../results/vem-20261207/v2-piloto.csv) y
[la extrapolación V2](../results/vem-20261207/v2-extrapolacion.csv).

### Reproducción de la reanudación

El directorio padre siguió montado como solo lectura al ejecutar los
comandos. Por eso se mantuvieron entradas extraídas, resultados brutos,
trazas y el manifiesto ampliado en `build/vem-cont/`. El manifiesto
original quedó en `build/manifest.json`, con su hash registrado en el
nuevo. Los resúmenes nuevos están en `results/vem-20261207/` y usan
terminadores LF. Los metadatos Git quedaron a cargo del orquestador.

```bash
base=/home/vgonzalez/Tesis-experiments/vem-20261207
python_vem="$base/ext/venv-polydim/bin/python"
export OPENBLAS_NUM_THREADS=1
GPOLYLLA_EXE="$PWD/build/src/exe/GPolyllaExe" \
  "$python_vem" -I -m unittest discover -s tools/tests
ctest --test-dir build --output-on-failure

c1=/home/vgonzalez/Tesis-experiments/campaign-20261103
"$python_vem" -I tools/investigate_vem_gate.py "$c1" results/vem-20261207/v0-resumen.json
nohup "$python_vem" -I tools/run_vem_batch.py \
  --origen "$base/ext/sorgente-dataset/repo" \
  --datos build/vem-cont/datos --salida build/vem-cont/v1 \
  --trabajadores 7 >build/vem-cont/v1.log 2>&1 &
nohup "$python_vem" -I tools/run_vem_pilot.py \
  --c1 /home/vgonzalez/Tesis-experiments/campaign-20261103 \
  --salida build/vem-cont/v2 --ejecutable "$PWD/build/src/exe/GPolyllaExperiment" \
  >build/vem-cont/v2-medicion.log 2>&1 &
"$python_vem" -I tools/summarize_vem_batch.py build/vem-cont results/vem-20261207
"$python_vem" -I build/vem-cont/crear-manifiesto.py
```

V1 escribe checkpoints atómicos por malla y solver. El piloto escribe uno
por preparación y por solver. Las pruebas finales del entorno se guardan en
`pruebas.log` y `ctest.log`. Las hipótesis HV se reportan descriptivamente
mientras D-03 siga pendiente.

## 2026-12-07 · Cavidades con crecimiento de bola y campaña C2

`CavityAlgorithm` conserva el criterio de la circunsfera de la semilla. Antes
de agregar un tetraedro, exige que su intersección con la celda consista en
una, dos o tres caras completas. Esas caras forman un disco. El conjunto de
vértices de la celda detecta contactos fuera del disco y un índice comprimido
de estrellas permite detectar contactos por arista consultando la
pertenencia a la semilla. Un candidato rechazado queda libre y puede
evaluarse de nuevo si se lo visita desde otra cara. La frontera se
reconstruye a partir de la pertenencia final.

El modo corregido viene activado por defecto. La API permite seleccionar
`CavityAlgorithm::Growth::Legacy` mediante `growth`. En
`GPolyllaExperiment`, el sufijo `-legacy` funciona con los órdenes
`ascending`, `descending`, `index` y `random`. El índice temporal
requiere cuatro índices `int` por tetraedro y un desplazamiento
`size_t` por vértice, más el desplazamiento final. En 64 bits son
`16 T + 8 (V + 1)` bytes. El índice se libera al terminar el crecimiento.

### Verificación rápida

Se usaron las 12 entradas sintéticas archivadas de cada escala en C1.
V0 cuenta mallas completas. La reducción es el promedio por malla de
`1 - celdas/tetraedros`. El porcentaje de kernel es la fracción de todas
las celdas con kernel confirmado por el evaluador primario. Las 24
pertenencias legacy tuvieron el mismo SHA-256 que en C1.

| Vértices objetivo | Variante | Pasa V0 | Reducción | Kernel confirmado |
|---:|---|---:|---:|---:|
| 1.000 | Corregida | 12/12 | 77,69 % | 99,26 % |
| 1.000 | Legacy | 2/12 | 77,71 % | 99,09 % |
| 5.000 | Corregida | 12/12 | 79,34 % | 99,18 % |
| 5.000 | Legacy | 1/12 | 79,37 % | 99,01 % |

En Release pasaron 14/14 pruebas de CTest, incluidas las de pinzamiento
por arista y por vértice, cobertura exacta de tetraedros en los cuatro
órdenes y entrada coplanar. Pasaron 20/20 pruebas de Python con el entorno
aislado de PolyDiM.

### Ejecución de C2

Desde la raíz del repositorio, con el binario Release en
`build/src/exe/GPolyllaExperiment`:

```bash
base=/home/vgonzalez/Tesis-experiments/vem-20261207
"$base/ext/venv-polydim/bin/python" -I tools/run_c2.py --root "$base/c2" --stage all
```

Las etapas son `e1-e2`, `e4`, `v0`, `e5`, `e6`, `analisis-c1`,
`v2`, `v4` y `v6`. `--stage` permite seleccionar una etapa.
Para reanudar, agregar `--resume` al comando. Para consultar el estado,
reemplazar `--stage all` por `--status`. Cada etapa guarda un resultado
JSON y un marcador con su SHA-256. `COMPLETADO.json` acredita que se
registraron todos los intentos, incluidos fallos y exclusiones. El
manifiesto fija las copias del binario, TetGen, scripts, oráculo Edge y
extensión de PolyDiM. C2 lee las entradas y líneas base de C1 desde el
archivo original y contrasta sus hashes con `SHA256SUMS`.

E5 ejecuta un calentamiento y diez mediciones por combinación, rota el
orden y aplica pausas de 120 s entre bloques. Usa las entradas congeladas
de hasta 4 millones de vértices y el límite de espacio de direcciones de
C1, equivalente a tres cuartos de la RAM visible. E6 mide la construcción
de los contenedores planos y la capacidad de las celdas para ambas
variantes. El análisis de C1 conserva las comparaciones pareadas y agrega
legacy a la comparación con Cavidades corregida.

V2 planifica 40 entradas y 600 combinaciones de malla, método y solver.
VEM usa el solver propio y PolyDiM. P1 usa el solver de referencia
existente. Cada caso se somete al gate topológico, con exclusiones
registradas, y se solicita κ₂ hasta el nivel objetivo de 64k. V4 calcula
Spearman por solver para los errores y κ₂, con `rho`, las cotas de
`f_K` y la mediana de la fracción volumétrica del kernel por celda.
V6 recoge tiempos, iteraciones PCG y RSS de V2. E5 y los solvers se
ejecutan secuencialmente. E1, E2, E4 y V0 usan hasta cuatro procesos.
El límite para los procesos individuales de V2 y V4 es 13 GiB.
Reservar la máquina durante E5 y V2 para reproducir las mediciones.

Se estiman **22 a 42 horas** de pared. E5 representa unas 12 horas según
las 5,29 horas acumuladas en las 220 repeticiones C1 de Cavidades,
duplicadas para la comparación y ajustadas por calentamientos y pausas.
El resto del rango extrapola el piloto de V2 y el costo observado de
evaluación geométrica en 1k/5k. El tiempo de κ₂ y la proporción de casos
elegibles pueden mover la duración fuera de ese intervalo. Las escalas
de 256k y 4 millones quedan por verificar. La condición de bola se aplica
a cada celda en una tetraedrización conforme. La existencia de un kernel
geométrico y la convergencia del solver se comprueban por separado.

El ensayo integral usó `--smoke --root "$base/c2-smoke-verificado"`.
Incluyó E5 y E6 a 500 vértices objetivo, E1/E2 con una entrada de 1k
por familia, E4 con el modelo seleccionado más pequeño y V2 con las
cuatro entradas de 1k más una nueva de Random 4k generada por TetGen.
Las nueve etapas completaron en **245,24 s**. V2 registró 51 soluciones
con κ₂, 12 exclusiones por V0 y 12 casos sin partición, con un RSS
máximo observado de 226,39 MiB. V4 generó 60 filas de correlaciones
sin fallos de evaluación geométrica. Se comprobó `--resume --stage all`
sobre ese directorio y se verificaron los hashes de los nueve
resultados contra `COMPLETADO.json`. La campaña de escala completa
quedó sin iniciar.

## 2026-12-07 · Preparación de C3

Se escribió el [prerregistro](preregistro-c2-c3.md) antes de consultar
resultados de C2. Las mediciones anteriores de C1, V1 y el piloto V2
sirvieron como antecedentes. D-03 sigue pendiente.

### Diagnóstico diferencial de Face

El subdirectorio `frozen/oracle` no existe en el archivo C1 disponible.
Se usó la copia archivada para Edge en
`runs/random_1000_s1/edge/oracle`, copiada al directorio de trabajo antes
de importar. En cada una de las 24 mallas de 500 y 1.000 vértices objetivo
se compararon identificadores de celda canonizados por orden de primera
aparición. Las dos implementaciones coincidieron en su cobertura y en
cada partición completa producida.

| Criterio | Particiones idénticas | Fallan por cobertura en ambos | Pasa V0 en ambos |
|---|---:|---:|---:|
| Face área | 9/24 | 15/24 | 3/24 |
| Face radio | 17/24 | 7/24 | 3/24 |

Las seis particiones completas por área que fallan V0 tienen aristas de
frontera no manifold. Una también tiene un enlace de vértice desconectado.
Las 14 particiones completas por radio que fallan V0 tienen aristas de
frontera no manifold y ocho tienen además enlaces de vértice desconectados.
El resultado apunta al método de reparación para estas entradas. El port
C++ quedó operativo como comparador sujeto a V0. El oráculo Edge entregó
24 particiones completas y 23 pasaron V0. En la restante el gate detectó
tetraedros desconectados por cara y una arista de frontera no manifold.
En el registro sintético más amplio de C1, Face sin reparación falla
principalmente por caras internas de barrera. Edge tiene además tres
mallas rechazadas por desconexión. En las 61 entradas de
`real-results.json` de C1, los 46 fallos de Edge tienen trazas de
desconexión. Face con reparación por área registra 57 fallos de cobertura
y uno de desconexión, y por radio registra 56 y uno respectivamente.
La comparación de errores Face y Edge queda condicionada a la cobertura
V0 que se informe por entrada.

### Dependencias e implementación

| Dependencia | Versión fijada | Compilación y formato |
|---|---|---|
| Voro++ | 0.4.6, `b0dac575a47af0f90b5b100e6dc199a493c7cb83` | Biblioteca estática. Exportador C++ con 17 cifras, semillas uniformes, recorte al cubo unitario y unificación de vértices geométricamente coincidentes con tolerancia 1e-11. |
| VoroCrust | `b5e0859d510e3c7134f9ec045bdbb846d15ca3db` | Release con OpenMP. GCC 15 requiere `-include cstdint` por el uso de `SIZE_MAX`. El [parche local](../tools/vorocrust-connectivity.patch) fija la semilla y exporta la incidencia cara–semilla que el VCG de PFLOTRAN omite. `GENERATE_VCG_FILE` activa la malla explícita. |
| fTetWild | `8118f810478e0e65a7bf2d8cecdc5e203a876e97` | Release con TBB habilitado y un hilo de ejecución. Deshabilitar TBB deja una inclusión de `oneapi/tbb.h` sin resolver. Se activó CMP0169 en modo OLD dentro de las recetas de libigl que invocan `FetchContent_Populate` y se extrajo `libgmp-dev` 6.3.0 del paquete Ubuntu fijado, sin instalación de sistema. Salida Medit ASCII. |
| Sorgente | `8274b2e4d05c47ce65316597cd9a5377a7fdef46` | Cinco niveles publicados de `tet-anisotropic` en REGN_FACE. |
| PolyDiM, Matplotlib | 4.0.2, 3.10.8 | La campaña congela la extensión y librerías de PolyDiM. El informe de instalación de Matplotlib en `ext/matplotlib-c3/install.json` conserva versiones y hashes de ruedas. |

Voro++ ajusta el número de semillas al número objetivo de vértices. En
VoroCrust, `R_MAX` controla el radio máximo y se calibra por dominio.
`R_MIN=0` usa el modo de superficie limpia y se conservan las
restricciones locales de rasgos de VoroCrust, con `LIP_CONST=0.5`. El historial de intentos y
la desviación de GDL quedan en el checkpoint. La conversión de VoroCrust
unifica IDs a distancia de redondeo dentro de 1e-11 de la diagonal y
descarta caras colapsadas. Ambas salidas pasan el mismo gate de incidencias y enlaces por medio de una subdivisión interna
conforme. REGN_FACE conserva las caras poligonales originales. El objetivo
de calibración es el total de vértices y el solver informa los GDL libres.

V5 ordena por tamaño los 58 aceptados de la selección C1 y sortea un
modelo por cada uno de 20 bloques consecutivos, con semilla 20261207.
fTetWild usa `-l` de 0,03, 0,021 y 0,015 de la diagonal de la caja.
Se fijaron estos valores tras el piloto de mallado C3 y antes de leer
resultados de C2. Los niveles piloto 0,12, 0,075 y 0,047 dejaban varios
casos sin GDL interiores. Tratamientos y solvers comparten la misma
tetraedrización dentro de cada repetición. fTetWild usa aleatoriedad
interna y produjo mallas distintas aun con un hilo en las pruebas de
repetición. Para inferencia se usa la primera repetición de cada nivel.
El análisis de costo incluye las repeticiones y cuenta las mallas
distintas por hash.
La solución fabricada original se evalúa en las coordenadas de cada
dominio y en sus vértices de Dirichlet. V3 usa perturbaciones de fracción
de paso local 1e-6 y 1e-3 en los vértices interiores de Grid. Para Random
agrega errores relativos integrados sobre celdas que contienen al menos
un tetraedro con diedro mínimo menor a 5°.

V7 usa rigidez VEM escalar, densidad y velocidad unitaria, y masa por
vértice igual al volumen elemental dividido por el número de vértices.
Además de la cota elemental, el humo calcula el autovalor global con
Dirichlet homogéneo en la variable dinámica. La interfaz 3D usada de
PolyDiM implementa el caso elíptico escalar. Quedó fuera la extensión a
elasticidad vectorial con masa consistente o concentrada.

### Lanzamiento y análisis

Ejecutar después del cierre de C2, desde la raíz del repositorio. C3
escribe bajo `c3/`, usa un proceso de cómputo por vez y limita su espacio
de direcciones a 13 GiB. Los fallos individuales cuentan en los
denominadores de cobertura y quedan en los checkpoints y trazas.

```bash
base=/home/vgonzalez/Tesis-experiments/vem-20261207
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 nice -n 19 \
  "$base/ext/venv-polydim/bin/python" -I tools/run_c3.py \
  --root "$base/c3" --stage all
```

Agregar `--resume` para recuperar la configuración congelada y
`--status` para consultar marcadores. El análisis acepta como entrada un
directorio exportado por el orquestador, con `v2.json`, `v4-pares.json` y
opcionalmente `v4-mallas.json`, `v0-mallas.json` por entrada y los resultados
geométricos `e1-e2.json`, `e4.json` y `e5.json`. Si V2
carece del diámetro medido, la regresión usa las nuevas mallas de V6 con
diámetro calculado por celda y reporta las series aparte. Las etapas de
costo repiten el mallado, la aglomeración y los solvers tres veces y
conservan un calentamiento más diez medidas en 64k. El costo de calibrar
las líneas base directas se registra por intento. El frente principal
usa el costo de la densidad elegida. Las cifras de humo solo verifican
el flujo. El humo omite repeticiones y usa los dos modelos seleccionados
con menos vértices de superficie.

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 nice -n 19 \
  "$base/ext/venv-polydim/bin/python" -I tools/analyze_c2_c3.py \
  --c3 "$base/c3" --output results/c2-c3
```

El presupuesto de planificación para C3 es **60 a 120 h de pared**.
Se estimó con los tiempos de 1k y 4k previos y la extrapolación archivada
del piloto hasta 256k. Un caso central de 80 soluciones por nivel en V6
y 1, 5, 30, 100 y 400 s por solución da unas 54 h para esa etapa con
3, 3, 3, 11 y 3 repeticiones. El resto cubre V3, V5, el control externo,
Voronoi y V7. Refinamiento real, calibración de VoroCrust, κ₂ y
elegibilidad pueden mover la duración fuera de este intervalo.

### Resultado del humo integral

`c3/smoke-entrega` completó las seis etapas en **205,39 s**. Se reanudó
con `--resume`, se consultó `--status` y se verificaron los seis hashes de
`COMPLETADO.json`. CTest Release pasó **14/14** y unittest con PolyDiM y
el ejecutable Release de CLI pasó **30/30**. El [análisis del humo](../results/c3-smoke/)
contiene CSV, JSON, PDF y PNG. El humo tiene dos escalas Voro++ y carece
de la exportación C2, por lo que las tablas de tasas, geometría y
Spearman se generan sin observaciones inferenciales.

- Voro++ produjo **985 y 4.095 vértices**, con 684 y 3.316 GDL libres.
  Pasó V0 y resolvió con builtin y PolyDiM en ambos niveles.
- VoroCrust produjo **1.812 vértices y 515 celdas** en el cubo, con 1.589
  GDL libres. Pasó V0 y resolvió con ambos solvers. La desviación del
  objetivo de 1.000 vértices fue 81,2 %. En Thingi10K 95794, dos radios
  dieron 21.875 vértices y excedieron el tope de humo de 6.000. En
  99276 se agotaron 25 s durante la generación de esferas de la
  superficie. El modo completo aumenta el tiempo por intento a 900 s
  y registra los casos que excedan su presupuesto. Voro++ sigue
  disponible como referencia independiente del cubo si VoroCrust no
  entrega curvas comparables en los dominios reales.
- El humo integral de fTetWild se ejecutó sobre 95794 y 99276 con
  `-l 0.18`. Ambos dominios pasaron V0 y resolvieron Poisson P1, con
  65 y 217 vértices y cero GDL libres. Se probaron además los tres
  niveles definitivos de refinamiento en los mismos modelos.
- V3 registró 22 soluciones, 14 exclusiones por V0 y cuatro fallos.
  PolyDiM reportó volumen incompatible con la frontera en algunos
  casos de Grid perturbada con ε=1e-6. El control grueso de Sorgente
  resolvió con ambos solvers.
- V7 verificó la desigualdad espectral global para los dos tratamientos
  Random de 1.000 vértices. Los cuatro casos del humo real produjeron
  cotas elementales. Como esas mallas no tenían GDL interiores, no
  tenían un autovalor global de Dirichlet que contrastar. Las pruebas
  de Python cubren la verificación global con uno y dos GDL libres.

Quedan pendientes las corridas de escala completa, la cobertura a
256k, la calibración real de VoroCrust, la validación de D-03 y la
inferencia C2+C3. C3 usa la estabilización dofi-dofi de los solvers ya
integrados. El barrido secundario D-recipe y fusión de caras no forma
parte del driver. La comparación de Edge usa la variante archivada.

## 2026-12-08 · Reanudación de C2 y cálculo de κ₂

El orquestador interrumpió V2 después de completar E1–E2, E4, V0,
E5, E6 y el análisis de C1. Desde 5.001 GDL libres, el estimador
anterior buscaba el menor autovalor con ARPACK en modo directo (`SA`).
Los autovalores pequeños de las matrices mal condicionadas convergían
lentamente. Si ARPACK fallaba, perdía la causa y devolvía `null`.
Hubo 21 soluciones a 16k con κ₂ nulo, y P1 en Random 64k agotó
el límite de dos horas. Edge propio en Random 16k había dedicado
574 s a κ₂ y quedó sin valor.

C2 y C3 calculan el extremo superior con `eigsh(which='LA')` y el
inferior con *shift-invert* en cero. La factorización dispersa de
SuperLU se reutiliza en las aplicaciones del operador inverso.
Los JSON guardan método, tolerancia espectral (`1e-6`), estado y
precisión (`exacta_a_tolerancia` para los extremos convergidos).
El reporte de fallo conserva el diagnóstico. `kappa_s` mide el
cálculo espectral por separado de ensamblaje, solución y posproceso.
Los límites de pared por proceso de solución son 5, 10 y 30 min
para los tramos hasta 16k, hasta 64k y sobre 64k, respectivamente.
C2 aplica los tramos al tamaño objetivo y C3 al número de vértices
de la entrada. El plan de medición de κ₂ se mantiene hasta 64k.
Al agotar el tiempo se termina el grupo completo del proceso, incluido
el solver que C3 lanza bajo `/usr/bin/time`.

| Nivel | Caso | `kappa_s` con el estimador nuevo |
|---:|---|---:|
| 16k | Grid P1 | 0,65 s |
| 16k | Random s1, P1 / Pairs PolyDiM / Edge propio / Cavidades propio | 1,25 / 1,33 / 1,63 / 2,03 s |
| 64k | Random s1, P1 / Edge propio | 24,81 / 29,41 s |
| 256k | Random s1, P1, piloto aislado | 508,36 s |

El piloto de 256k ensambló la matriz P1 en forma vectorizada y midió
los extremos sobre 255.992 GDL libres. Dio κ₂ ≈ 5,164 × 10⁹
y un RSS máximo de 8,72 GiB para el proceso. Extrapolar su tiempo a
78 soluciones añadiría unas 11 h solo para ese nivel en C2.
En 256k, ambas campañas registran κ₂ como omitido, con `kappa_s: null`,
acorde al alcance del plan.

La prueba unitaria contrasta con `numpy.linalg.eigvalsh` en matrices
SPD densas de espectro conocido y exige diferencia relativa menor a
`1e-6`. En 16k, tres ejecuciones completas con referencia archivada
difieren en `5,31e-14` (Grid P1), `2,43e-9` (Random Cavidades propio)
y `1,06e-8` (Random Pairs PolyDiM). En otros tres controles P1 con
ensamblaje vectorizado la diferencia máxima fue `2,28e-7`. Edge
propio en Random 16k recuperó κ₂ = 21.408.287. Pasaron CTest (14/14)
y el entorno aislado de Python (31/31 con `GPOLYLLA_EXE`).

El ensayo de reanudación en una copia de `c2-smoke-verificado`
recalculó una solución con κ₂ nulo y un timeout inyectado. Se
verificaron los hashes de los seis marcadores previos, el checkpoint
numérico reutilizado y los archivos de la enmienda. Una tarea aislada
de C3 a 1k confirmó el cálculo y sus metadatos. El directorio
original de C2 se consultó en modo de solo lectura. Desde la raíz
del repositorio, el comando para continuar desde la primera etapa
pendiente (V2) y completar V4 y V6 es

```bash
base=/home/vgonzalez/Tesis-experiments/vem-20261207
"$base/ext/venv-polydim/bin/python" -I tools/run_c2.py \
  --root "$base/c2" --resume --stage all \
  --refreeze-tools "V2: cálculo de κ₂ con shift-invert y reintento de checkpoints"
```

La recongelación registra motivo, fecha y hashes anterior y nuevo
en `manifest.json` (`amendments`). V2 reutiliza 213 soluciones con
κ₂ numérico ya archivadas y las exclusiones de cobertura. Quedan
21 recálculos en 16k y 240 combinaciones previstas en 64k/256k,
incluido el timeout de P1 en 64k.

Presupuesto provisional de pared, en ejecución secuencial y suponiendo
una elegibilidad similar al 65 % observado a 16k. Para C2 restan
**17–40 h**, incluidos preparación, V2 y V4. El cálculo usa unos
78 casos elegibles por nivel grande, 80–180 s por caso a 64k y
300–650 s a 256k, más el gate, la preparación y el costo geométrico
de V4. El tiempo de V4 se extrapola de la mediana de 127 s por
evaluación a 50k en E1–E2. Para C3 se estiman **65–140 h**, con
aproximadamente 6 h de κ₂ en el escenario central de 80 soluciones
por repetición a 64k y 11 repeticiones. El rango incluye sensibilidad
a la calibración del mallado real, la elegibilidad y la dispersión
de costos geométricos.

## 2026-12-08 · Comparadores de Álvarez y reconstrucción de P005

Se fijó `new_version@c1158b1345584dde909834d9cd298aeb3f2c181d`
y se registraron las cinco ramas, la búsqueda de la memoria,
las fórmulas activas, las decisiones de adaptación y la cobertura
por tamaño en [el antecedente de Álvarez](antecedente-alvarez.md).
Se enmendó [el prerregistro](preregistro-c2-c3.md) antes del humo
de los comparadores. C3 a escala de campaña queda sin iniciar.

Se incorporaron `polylla-geometry`, `v2-polylla` y los comparadores
nuevos en V5. Geometría vuelve a usar `evaluate.py` y conserva CSV
por celda. V0 se registra aparte de las métricas. Una malla puede
generar métricas diagnósticas tras fallar V0 si su cobertura es
completa. Para VEM se exige V0 favorable.

- CTest en `build/` aprobó 14/14. El descubrimiento de Python con
  `-I` y `GPOLYLLA_EXE` apuntando al ejecutable de `build/` aprobó
  35/35, incluidas cuatro pruebas nuevas sobre Alg4 y el orden del abanico.
- Humo de geometría, 383 s. Tres Random archivadas de 500, 1.000 y
  5.000 vértices objetivo y Thingi 95794. Se registraron 60 filas,
  con 34 evaluaciones geométricas y 26 exclusiones por cobertura.
  Dentro de las 34 evaluadas, 18 quedaron excluidas de VEM por V0.
  Una comprobación adicional sobre Random 500 confirmó V0, geometría
  y P1 con la separación final del gate y la tarea de calidad.
- Humo de V2, 12 s. Random 500 produjo 9 soluciones con P1, builtin
  y PolyDiM según la variante, y 11 exclusiones por V0.
- Humo de V5, 117 s. Thingi 95794 y 99276 a `-l 0.18`. Los
  comparadores incorporados produjeron 34 de las 60 soluciones y
  una de las dos exclusiones V0 de la etapa. VoroCrust tuvo dos
  fallas fuera de los comparadores añadidos, por el tope smoke
  de 6.000 vértices y el timeout de 25 s.
- Se probaron las cuatro familias C1 con semilla 1 en 500, 1.000 y
  5.000, en 156 ejecuciones livianas aisladas para medir cobertura
  y V0. Las pertenencias y los diagnósticos quedaron en la raíz temporal.

Raíces temporales de verificación en esta máquina: `/tmp/c3-alvarez.jHMMQn` (geometría y V2),
`/tmp/c3-alvarez-v5.NWhFTU` (V5) y `/tmp/alvarez-v0.kNj30v` (auditoría V0, `v0.jsonl`).

El nuevo presupuesto secuencial es **75–180 h de pared**. Al
presupuesto previo de 65–140 h se suman 5–15 h para las 80 entradas
geométricas, 3–12 h para V2 y 2–13 h para los solvers adicionales
de V5. Geometría se escala con los tiempos de C1, incluida su
mediana de 127 s por evaluación a 50k. En VEM el rango depende de
la proporción de mallas que pasa V0, del costo de PolyDiM y de los
niveles Thingi. Es una estimación de planificación a partir de
humo y C1.
