# Agotamiento del pool de conexiones a la base de datos

Palabras clave: pool, conexiones, hikari, timeout, base de datos, lentitud

## Síntomas
- Latencia que se pega a un valor fijo (el timeout del pool) y errores 5xx en cascada aguas arriba.
- En logs: "timeout esperando conexión del pool".

## Diagnóstico
1. Compara las conexiones a BD del servicio con el máximo de su pool: si están planas en el máximo, el pool está agotado.
2. Revisa la base de datos (CPU, latencia de consultas, conexiones totales). Si la BD está sana, el cuello de botella es el pool de la aplicación, no la BD.
3. Busca qué cambió el tamaño del pool: despliegues recientes y cambios de configuración.

## Corrección
- Restaurar el tamaño del pool (definir la variable o corregir el valor) y reiniciar, o hacer rollback a la versión anterior.
- Después: verificar que conexiones_bd vuelve a su nivel normal y que la tasa de error baja.
