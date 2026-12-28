[SIGEM-SJ](../README.md) / [Documentación](../README.md#documentación) / Uso de inteligencia artificial

# Uso de inteligencia artificial

El Grupo 01 utilizó herramientas de IA generativa para preparar código, documentación y pruebas de SIGEM-SJ. Cada integrante responde por las decisiones y los cambios que presenta. Los enlaces permiten revisar el trabajo integrado y las observaciones del equipo.

## Registro de herramientas

| Integrante | Empresa | Herramienta | Actividad y revisión |
| --- | --- | --- | --- |
| Antony Cajamarca | Anthropic | Claude | Desarrollo y revisión de [Ventas](https://github.com/aledash3/sigem-sj-backend/pull/14), promociones, cobros, anulaciones y facturación simulada. |
| David Cruz | OpenAI | Codex | Inicialización del repositorio, [CI](https://github.com/aledash3/sigem-sj-backend/pull/9), [dependencias](https://github.com/aledash3/sigem-sj-backend/pull/10), [Caja](https://github.com/aledash3/sigem-sj-backend/pull/11), [Reportes](https://github.com/aledash3/sigem-sj-backend/pull/12), [conciliación de importes](https://github.com/aledash3/sigem-sj-backend/pull/18), [documentación inicial](https://github.com/aledash3/sigem-sj-backend/pull/13) y [guías, OpenAPI y búsqueda de clientes](https://github.com/aledash3/sigem-sj-backend/pull/19). |
| Alan España | OpenAI | Codex | Análisis de observaciones y propuestas de cambios y pruebas para [Proveedores](https://github.com/aledash3/sigem-sj-backend/pull/15) e [Inventario](https://github.com/aledash3/sigem-sj-backend/pull/16). |
| Patricio Proaño | Anthropic | Claude Code | Correcciones de la revisión de [Configuración](https://github.com/aledash3/sigem-sj-backend/pull/8). |
| Hugo Saldarriaga | OpenAI | Codex | [Clientes y fiados](https://github.com/aledash3/sigem-sj-backend/pull/17), abonos, integración con Ventas y Caja, pruebas y ajustes de CI. |

## Revisión crítica y evidencias

La revisión compara la propuesta con la regla de negocio, identifica la capa responsable y prueba los caminos de éxito y error. Estos ejemplos resumen correcciones del equipo. La atribución de cada fragmento a una interacción concreta corresponde al anexo individual.

| Área | Riesgo identificado | Cambio y forma de comprobarlo |
| --- | --- | --- |
| Configuración | Aceptar campos nulos o parámetros fuera de rango. | Se validaron entradas, tipos y rangos en [Productos](../tests/test_producto.py) y [Parámetros](../tests/test_parametro.py). También se verificaron la longitud de [`JWT_SECRETO`](../tests/test_configuracion.py) y la [inmutabilidad de la bitácora](../app/esquema.py). |
| Proveedores e Inventario | Un pedido y su factura podían registrar costos distintos o bloquearse al recibirse simultáneamente. | Se priorizó el [costo facturado](../tests/inventario) y se ordenaron los bloqueos. [Dos recepciones concurrentes](../tests/test_inventario_concurrencia.py) dejan un único ingreso. |
| Ventas | Un reenvío podía duplicar un cobro o aceptar una operación distinta. | Se compara el contenido asociado a `id_origen`. [Las pruebas de Ventas](../tests/ventas) verifican reintentos, rechazo de cambios y reversión en caja. |
| Clientes | Dos cajas podían comprometer el mismo crédito disponible. | El bloqueo del cliente protege el límite durante la operación. La [prueba concurrente](../tests/test_cliente_concurrencia.py) simula dos cajas. |
| Caja y Reportes | Un cálculo con distintos tipos de IVA o un fiado anulado podía descuadrar los totales. | Se concilian importes por línea y se distingue el momento de la anulación. [Reportes](../tests/reportes) contrasta los saldos con el [arqueo de Caja](../tests/test_caja.py). |

La [guía de pruebas](pruebas.md) enlaza los resultados de Ruff, Pytest, PostgreSQL y la construcción en Docker. La autorización del SRI se verificó con una simulación. Las pruebas externas pendientes constan en el [alcance](requisitos.md#alcance-y-limitaciones).

## Mantenimiento de la T02.04

David Cruz utilizó Codex para revisar el código integrado en `desarrollo`, dividir módulos y pruebas, reproducir errores y añadir controles al CI. La reorganización se hizo exclusivamente para aplicar buenas prácticas y Clean Code. Los cambios de comportamiento se registraron por separado con sus pruebas de regresión.

El trabajo original corresponde a Patricio Proaño (Configuración), Antony Cajamarca (Ventas), Hugo Saldarriaga (Clientes), Alan España (Proveedores e Inventario) y David Cruz (Caja, Reportes e integración continua). El historial conserva la autoría de cada contribución.

En la ampliación de cobertura, David Cruz utilizó Codex para proponer y ejecutar pruebas aisladas de controladores, consultas y fechas. La revisión de [Caja](../tests/unit/test_caja_unit.py) detectó que verificar únicamente el monto permitiría confundir un abono con una venta. En una copia temporal, sustituir `ABONO` por `VENTA` hizo fallar la comprobación del tipo de movimiento. Al restaurar el código la prueba pasó.

Para la T02.04 cada integrante registra en su anexo individual las interacciones utilizadas, con la herramienta, el prompt, la respuesta y la revisión crítica. Debe identificar la prueba asistida y explicar en un máximo de 100 palabras qué error detecta y qué se corrigió.

## Anexo individual de la T02_03

El registro público resume el trabajo del grupo. Cada estudiante documenta **cada interacción utilizada** en el anexo de su PDF individual y presenta al menos un fragmento de código elaborado con apoyo de IA.

1. Identifica la herramienta y la tarea en la que la utilizaste.
2. Incluye el prompt original y la respuesta obtenida. Identifica el fragmento, archivo o cambio que revisaste.
3. En un máximo de 100 palabras por revisión crítica, explica si el código respeta las capas, cómo trata validaciones y errores y qué corregiste antes de integrarlo.
4. Relaciona la revisión con una prueba concreta o un resultado observado. Si una comprobación quedó pendiente, indícalo.

Usa tus registros originales. Mantén los informes personales, credenciales y datos privados fuera del repositorio público.

---

[← Guía de contribución](../CONTRIBUTING.md) · [Índice](../README.md#documentación) · [Inicio →](../README.md)
