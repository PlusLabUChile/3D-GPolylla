# Prerregistro C2–C3 · 2026-12-07

Registrado antes de consultar resultados V2 de C2. Se leyó el plan y la
bitácora de preparación, incluidos los pilotos previos. Todos los umbrales
de §3 se consignan como **propuestos; pendientes de validación con el profesor
guía (D-03)**. Mientras siga pendiente, las conclusiones son descriptivas.

| Hipótesis | Variable primaria y criterio propuesto |
|---|---|
| H-geometry | En la misma entrada y orden, Cavidades corregida aumenta la proporción de mallas que pasan V0 respecto de legacy. Reportar diferencias de reducción y kernel confirmado, tiempo y RSS, sin umbral adicional. |
| HV1 | Pendiente log(error) sobre log(h) de Cavidades en las cuatro familias, L² entre 1,8 y 2,2, H¹ entre 0,85 y 1,15. |
| HV2 | Mediana Cavidades/P1 ≤ 1,25 para L² y H¹ a GDL fijo. Informar también si queda bajo 1. |
| HV3 | Mediana de κ₂ Cavidades/VEM-tets < 1 en Random. Grid perturbada y control anisotrópico son secundarios. |
| HV4 | IC95 % de diferencia pareada Cavidades−Face excluye 0 del lado favorable para L², H¹ y κ₂. Si incluye 0, el contraste queda inconcluso. Una afirmación de equivalencia requiere un margen acordado previamente. |
| HV5 | Spearman entre ϱ y error relativo ≤ −0,6 en el agregado. Informar también f_K, componentes de ϱ y kernel por celda, estratificación por familia y nivel, y κ₂. |
| HV6 | Expectativa descriptiva de ventaja de Cavidades en tiempo total y de VoroCrust en error a GDL comparable. Comparar frentes error–GDL, error–tiempo y error–RSS. Sin umbral. |
| HV7 | Mediana del paso crítico conservador Cavidades/VEM-tets > 1 en Random y Thingi10K, por separado. Comparar con autovalor global en casos pequeños. |

La unidad es la malla. Los pares comparten entrada, orden y representación de
caras cuando corresponda, y solver y estabilización salvo el contraste P1.
Verificar GDL efectivos. Para tasas, ajustar mínimos cuadrados en escala
logarítmica a los cinco niveles, por semilla, con IC95 % t del ajuste y h
medido como diámetro máximo. Series incompletas se informan como exploratorias.
PolyDiM es el análisis primario y el solver propio se informa por separado.
Las mallas independientes usan curvas y frentes dentro de cada dominio.
Reportar GDL efectivos y cobertura de escalas. Métricas secundarias incluyen
L∞, nnz, iteraciones PCG, error en celdas que contienen tetraedros con diedro
mínimo < 5°, estabilización, triangulación de caras y costo por etapa.
RSS total es el máximo de procesos secuenciales y el tiempo total suma
mallado, aglomeración, ensamblaje y solución.

Usar bootstrap percentil de 10.000 réplicas con semilla 20261207, remuestreando
pares completos. Remuestrear modelos completos para Thingi10K cuando haya
varios niveles por modelo. Dar n y tamaño de efecto con IC95 %. Para HV2, HV3 y
HV4 aplicar Holm a α=0,05 en tres familias, una por hipótesis, incluyendo todos
los contrastes primarios por familia de entrada o dominio y métrica del solver
primario. En HV4 incluir ambas variantes Face. Usar pruebas de signos sobre
contrastes pareados respecto de cada umbral, omitiendo empates y registrando su
cantidad. HV2 y HV3 son unilaterales, HV4 bilateral. Reportar p crudos y
ajustados. Los contrastes secundarios son exploratorios.

Registrar denominadores planificados e intentados. Conservar fallas de
generación, reparación, V0, importación, solución y límites de recursos como
fallas por etapa. Excluir del análisis numérico solo pares incompletos, mallas
que fallen V0, GDL incompatibles en pares, métricas ausentes o no finitas y
razones con denominador cero. No filtrar errores grandes ni slivers.
Reportar por separado κ₂ estimado y su método. Los ensayos de humo quedan fuera
de inferencia y los resultados del port Face anterior conservan su identidad.

Aclaración del 2026-12-07 tras el piloto de mallado C3, todavía sin
consultar V2 de C2. En V5 se fijan `-l` en 0,03, 0,021 y 0,015 de la
diagonal de la caja. Los casos con cero GDL libres se conservan en la
cobertura y en las salidas descriptivas. Las tasas y contrastes de
Poisson requieren GDL libres. Para inferencia se toma la primera
malla de cada nivel y semilla preseleccionada, y las repeticiones
adicionales se usan para el análisis de costo.
