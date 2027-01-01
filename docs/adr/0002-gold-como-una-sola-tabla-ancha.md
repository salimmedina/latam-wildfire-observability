# Gold como una sola tabla ancha (OBT)

Gold es una única tabla con una fila por día y división, en vez de un esquema en estrella o varias tablas de métricas. Todas las preguntas del dashboard comparten ese grano, el volumen es pequeño y una sola tabla se actualiza en una única transacción. A cambio, se repiten los nombres de división y no se pueden calcular medianas de FRP desde gold; para eso está silver. Si aparecen hechos con otro grano, como eventos de fuego, conviene reconsiderar una estrella.
