# Observabilidad de incendios en LATAM

Compara la actividad de fuego en Latinoamérica y el Caribe entre años, junto con las condiciones climáticas que la acompañan.

## Language

**Detección**:
Un píxel en el que un satélite observó una anomalía térmica en un momento dado. No equivale a un incendio: un incendio puede producir cientos, y también las producen volcanes, industria y quemas agrícolas.
_Avoid_: Incendio, foco, hotspot

**Evento de fuego**:
Un grupo de detecciones cercanas en espacio y tiempo que se interpretan como un mismo fuego. Previsto para una versión posterior.
_Avoid_: Incendio, cluster

**LATAM**:
México, Centroamérica, Sudamérica y el Caribe, incluidos Guyana, Surinam, la Guayana Francesa y Puerto Rico.
_Avoid_: Sudamérica, región

**División**:
La primera división administrativa de un país (estado, región, provincia o departamento).
_Avoid_: Región, zona

**Año base**:
El año contra el que se compara otro. El inicial es 2025.
_Avoid_: Año anterior, histórico

**Contexto climático**:
Las condiciones meteorológicas que acompañan a las detecciones de un lugar y una fecha. Expresa asociación, no causa ni riesgo.
_Avoid_: Riesgo, predicción

**Fuente estática**:
Un lugar que genera detecciones de forma persistente sin ser un fuego de vegetación, como un volcán o una planta industrial.
_Avoid_: Falso positivo, ruido

**Detección ambigua**:
Una detección que puede no ser un fuego, por ejemplo un reflejo del sol, sin evidencia suficiente para descartarla. Se cuenta y se señala.

**Detección provisional**:
Una detección publicada casi en tiempo real que la NASA todavía no ha reemplazado por su versión de calidad científica.
_Avoid_: NRT, preliminar

**Punto climático**:
Una ubicación fija y representativa del área de una división, donde se mide su contexto climático. Una división extensa tiene varios.
_Avoid_: Estación, centroide

**Avance**:
Las detecciones acumuladas desde el 1 de enero hasta una fecha, comparadas con las del año base a esa misma fecha.
_Avoid_: Crecimiento, progreso
