# Tarea programada sincronizar-catalogo (inventario-api)

Palabras clave: inventario, cpu, tarea programada, lote, catálogo, stock

- Corre todos los días a las 14:15 y dura entre 20 y 30 minutos.
- Es normal que la CPU de inventario-api suba a 85-95 % y que en base-datos aparezcan UPDATE de stock lentos (1-2 s).
- Usa su propio pool (usuario inventario_batch); no comparte conexiones con pagos-api ni carrito-api.
- Solo es un problema si dura más de 45 minutos o si inventario-api empieza a devolver 5xx.
