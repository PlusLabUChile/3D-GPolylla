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
