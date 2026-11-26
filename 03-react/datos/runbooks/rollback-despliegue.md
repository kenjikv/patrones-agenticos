# Rollback de un despliegue

Palabras clave: rollback, despliegue, versión, revertir

1. Confirma la versión anterior estable en el historial de despliegues.
2. Ejecuta `deploy rollback <servicio> --a <version>` (tarda unos 2 minutos).
3. Vigila latencia p95 y tasa de error durante 10 minutos.
4. Abre un ticket para corregir la causa antes de volver a desplegar.
